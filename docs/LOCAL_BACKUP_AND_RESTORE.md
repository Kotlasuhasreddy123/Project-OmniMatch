# Back up and restore synthetic visits

This guide makes an encrypted backup of the local SQLite database and tests a restore without replacing the live database. It is for the synthetic-data installation. It does not back up the Qdrant index, model cache, environment configuration, or anything outside SQLite. The live database and the restored file are not encrypted by this tool. Backups do not establish clinical or production security readiness.

## Before starting

Start Docker and OmniMatch. Use a terminal on the computer that owns the installation. Choose a strong, unique passphrase and store it separately from the backup. The tool prompts for it without putting it in the command or Git history. If the passphrase is lost, the encrypted backup cannot be recovered. Make sure the destination folder is accessible only to the intended operator. Backups contain all accounts' saved synthetic records, even though the archive is encrypted.

The utility uses SQLite's online backup API to copy a consistent database snapshot into memory, checks its integrity, and protects the archive using AES-256-GCM with a random salt and nonce. The key is derived from the passphrase with scrypt (N=16384, r=8, p=1). It refuses to overwrite an existing file. For a WAL-mode snapshot it normalizes SQLite's documented journal-format header bytes for in-memory restore, then checks the serialized image again. Its 256 MiB limit is intended for this local demonstration; large databases and resource limits need additional planning. Memory pages may be swapped by the operating system. See the [SQLite file format](https://www.sqlite.org/fileformat.html#the_database_header) for the header fields.

## Create an encrypted backup

Choose a new filename each time. This example saves the encrypted archive in the existing backend volume:

```powershell
docker exec -it omni_backend python -m app.backup_synthetic create --database /app/data/omni_match.db --archive /app/data/synthetic-backup-01.enc
```

Enter the passphrase twice when prompted. The archive stays inside the Docker volume until you copy it elsewhere. **Check that the destination filename does not already exist**, because `docker cp` can replace a file. For example, from a folder you choose on your computer:

```powershell
docker cp omni_backend:/app/data/synthetic-backup-01.enc ./synthetic-backup-01.enc
```

Protect both the archive and its destination, and keep the passphrase elsewhere. Do not commit archives, environment files or passphrases to GitHub. Losing the Docker volume also loses archives left only in that volume.

## Test a restore to a separate path

The following creates a **new unencrypted** SQLite file in the backend container's temporary directory. It does not replace the live database. Use a different destination name if this one already exists.

```powershell
docker exec -it omni_backend python -m app.backup_synthetic restore --archive /app/data/synthetic-backup-01.enc --destination /tmp/synthetic-restore-check-01.db
```

Enter the backup passphrase. The tool authenticates the archive and checks the SQLite snapshot before creating the new file. An incorrect passphrase or altered archive must fail. A successful message means those checks completed; it does not automatically verify every visit or the full application. The temporary restored file disappears when the container is recreated. For a real recovery, plan and test a controlled restore with the service stopped and the existing volume preserved; do not overwrite the live database or delete volumes as a shortcut.

## Limits and remaining work

The automated tests exercise disposable synthetic databases, including committed SQLite WAL data, wrong passphrases, altered archives and overwrite prevention. A local integration rehearsal also restored an encrypted snapshot containing a reviewed, archived visit and a pending matching job. With an independently prepared temporary Qdrant collection and cached embeddings, the pending job completed, both visits appeared in the owner's timeline, and a second test identity could not see them. This test uses simulated identities and a temporary database; it does not restore the Qdrant index, exercise a real account, or prove recovery of a live installation.

These tests are not an independent cryptographic review or a full disaster-recovery drill. Production would also need verified encrypted live storage, a backup policy and schedule, key management, access controls, off-machine backup retention, Qdrant recovery or reindexing, and a documented end-to-end restore exercise. Continue to use synthetic patient data only.
