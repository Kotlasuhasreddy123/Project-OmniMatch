"""Backup tests use only disposable SQLite databases and synthetic content."""
import sqlite3

import pytest
from cryptography.exceptions import InvalidTag

from app.backup_synthetic import create_backup, restore_backup


def test_encrypted_backup_round_trip_and_no_overwrite(tmp_path):
    database, archive, restored = (tmp_path / name for name in ['source.db', 'backup.enc', 'restored.db'])
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE visits (owner TEXT, label TEXT)')
        db.execute('INSERT INTO visits VALUES (?, ?)', ('fictional-owner', 'fictional-patient'))
    create_backup(database, archive, 'a synthetic testing passphrase')
    assert b'fictional-patient' not in archive.read_bytes()
    restore_backup(archive, restored, 'a synthetic testing passphrase')
    with sqlite3.connect(restored) as db:
        assert db.execute('SELECT * FROM visits').fetchall() == [('fictional-owner', 'fictional-patient')]
    with pytest.raises(FileExistsError):
        restore_backup(archive, database, 'a synthetic testing passphrase')
    with pytest.raises(FileExistsError):
        create_backup(database, archive, 'a synthetic testing passphrase')


def test_wrong_password_or_modified_archive_creates_no_database(tmp_path):
    database, archive, restored = (tmp_path / name for name in ['source.db', 'backup.enc', 'restored.db'])
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE visits (label TEXT)')
    create_backup(database, archive, 'correct passphrase')
    with pytest.raises(InvalidTag):
        restore_backup(archive, restored, 'incorrect passphrase')
    assert not restored.exists()
    contents = bytearray(archive.read_bytes())
    contents[-1] ^= 1
    archive.write_bytes(contents)
    with pytest.raises(InvalidTag):
        restore_backup(archive, restored, 'correct passphrase')
    assert not restored.exists()


def test_backup_includes_committed_wal_data(tmp_path):
    database, archive, restored = (tmp_path / name for name in ['wal.db', 'wal.enc', 'copy.db'])
    writer = sqlite3.connect(database)
    try:
        writer.execute('PRAGMA journal_mode=WAL')
        writer.execute('CREATE TABLE visits (label TEXT)')
        writer.execute("INSERT INTO visits VALUES ('synthetic-wal-visit')")
        writer.commit()
        create_backup(database, archive, 'a synthetic testing passphrase')
        restore_backup(archive, restored, 'a synthetic testing passphrase')
        with sqlite3.connect(restored) as db:
            assert db.execute('SELECT label FROM visits').fetchone()[0] == 'synthetic-wal-visit'
    finally:
        writer.close()
