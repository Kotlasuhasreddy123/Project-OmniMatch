"""Encrypted SQLite backups for the synthetic-data local installation.

The live database is never overwritten. Backup and validation use in-memory
SQLite snapshots; restored databases are ordinary, unencrypted SQLite files.
This utility does not back up Qdrant or establish production compliance.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

MAGIC = b'OMNIMATCH-SYNTHETIC-BACKUP-1\x00'
SALT_BYTES = 16
NONCE_BYTES = 12
MAX_BYTES = 256 * 1024 * 1024


def _key(password: str, salt: bytes) -> bytes:
    if not password:
        raise ValueError('A nonempty backup passphrase is required.')
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**14, r=8, p=1, dklen=32)


def _new_file(path: Path):
    # Exclusive creation prevents accidental replacement, including symlinks.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, 'wb')


def create_backup(database: Path, archive: Path, password: str) -> None:
    if not database.is_file():
        raise FileNotFoundError('The source database does not exist.')
    source = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
    snapshot = sqlite3.connect(':memory:')
    try:
        if (source.execute('PRAGMA page_count').fetchone()[0] *
                source.execute('PRAGMA page_size').fetchone()[0] > MAX_BYTES):
            raise ValueError('Database exceeds the 256 MiB in-memory backup limit.')
        source.backup(snapshot)
        page_count = snapshot.execute('PRAGMA page_count').fetchone()[0]
        page_size = snapshot.execute('PRAGMA page_size').fetchone()[0]
        if page_count * page_size > MAX_BYTES:
            raise ValueError('Database exceeds the 256 MiB in-memory backup limit.')
        if snapshot.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Database integrity check failed.')
        payload = snapshot.serialize()
        # A complete in-memory backup of a WAL database retains WAL header
        # version bytes, which cannot be reopened by SQLite's in-memory
        # deserialize API. The backup contains committed pages, not a WAL file.
        # Normalize the documented read/write version bytes to rollback mode.
        if payload.startswith(b'SQLite format 3\x00') and payload[18:20] == b'\x02\x02':
            payload = payload[:18] + b'\x01\x01' + payload[20:]
        # Check the exact serialized image that will later be restored.
        verification = sqlite3.connect(':memory:')
        try:
            verification.deserialize(payload)
            if verification.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Serialized backup failed its integrity check.')
        finally:
            verification.close()
    finally:
        snapshot.close()
        source.close()
    salt, nonce = secrets.token_bytes(SALT_BYTES), secrets.token_bytes(NONCE_BYTES)
    header = MAGIC + salt + nonce
    encrypted = AESGCM(_key(password, salt)).encrypt(nonce, payload, header)
    with _new_file(archive) as output:
        output.write(header + encrypted)


def restore_backup(archive: Path, destination: Path, password: str) -> None:
    if archive.stat().st_size > MAX_BYTES + 1024:
        raise ValueError('Backup exceeds the 256 MiB in-memory restore limit.')
    data = archive.read_bytes()
    header_size = len(MAGIC) + SALT_BYTES + NONCE_BYTES
    if len(data) < header_size + 16 or not data.startswith(MAGIC):
        raise ValueError('The file is not a supported OmniMatch backup.')
    salt = data[len(MAGIC):len(MAGIC) + SALT_BYTES]
    nonce = data[len(MAGIC) + SALT_BYTES:header_size]
    payload = AESGCM(_key(password, salt)).decrypt(nonce, data[header_size:], data[:header_size])
    snapshot = sqlite3.connect(':memory:')
    try:
        snapshot.deserialize(payload)
        if snapshot.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('Restored database failed its integrity check.')
        # Reserve a new path only after authentication and integrity checks.
        with _new_file(destination):
            pass
        try:
            restored = sqlite3.connect(destination)
            try:
                snapshot.backup(restored)
            finally:
                restored.close()
        except Exception:
            # This exact path was exclusively created by this call.
            destination.unlink(missing_ok=True)
            raise
    finally:
        snapshot.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    create = commands.add_parser('create', help='Create a new encrypted backup')
    create.add_argument('--database', type=Path, required=True)
    create.add_argument('--archive', type=Path, required=True)
    restore = commands.add_parser('restore', help='Restore to a new unencrypted SQLite file')
    restore.add_argument('--archive', type=Path, required=True)
    restore.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    password = getpass.getpass('Backup passphrase: ')
    if args.operation == 'create':
        if password != getpass.getpass('Repeat passphrase: '):
            raise SystemExit('Passphrases do not match; no backup created.')
        create_backup(args.database, args.archive, password)
        print('Encrypted backup created. Store it and its passphrase separately.')
    else:
        try:
            restore_backup(args.archive, args.destination, password)
        except InvalidTag:
            raise SystemExit('Backup could not be authenticated. Check the passphrase and backup file.') from None
        print('Restored to the new path. The restored SQLite file is not encrypted by this tool.')


if __name__ == '__main__':
    main()
