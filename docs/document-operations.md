# Private document operations

LexFlow accepts PDF, Word DOCX, UTF-8 TXT, JPEG, and PNG files of at most 10 MiB.
A document's file is immutable. Upload a separate document to replace it and archive
the previous one when appropriate. Authorized users find archives through the
**Archived** filter in the case's document list.

## Hosted scanning and storage

### Supabase private bucket on Render

The Render demo supports the private `lexflow-documents` bucket through Supabase's
S3-compatible API. Keep **Public** off. Do not add public read/list policies. Django
continues to authorize each download; the backend does not return public or signed
object URLs. Static assets continue to use WhiteNoise.

In Supabase, open Storage's **S3 configuration** and copy the endpoint and region.
Generate a dedicated pair of S3 access keys there. These are not the database
password, project publishable key, or Resend key. Set these environment variables
in Render:

```text
DJANGO_DOCUMENT_STORAGE=supabase
SUPABASE_STORAGE_BUCKET=lexflow-documents
SUPABASE_S3_ENDPOINT_URL=https://YOUR_PROJECT_REF.storage.supabase.co/storage/v1/s3
SUPABASE_S3_REGION=REGION_FROM_SUPABASE
SUPABASE_S3_ACCESS_KEY_ID=YOUR_S3_ACCESS_KEY_ID
SUPABASE_S3_SECRET_ACCESS_KEY=YOUR_S3_SECRET_ACCESS_KEY
```

Copy the exact endpoint shown by Supabase; it may use the project's main hostname
instead of the direct storage hostname. Never commit the keys or put them in a
template, browser, or screenshot. Supabase S3 keys bypass RLS and have access across
the project's buckets, so they belong only in the server's secret environment.
See [Supabase S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication).

After pushing and redeploying, an operator can run the read-only connection check
locally with the same storage variables and the required Django/database settings:

```sh
uv run python manage.py check_private_storage --settings=config.settings.render_demo
```

This checks reachability, not bucket privacy or write permission. It does not
modify files. The storage setting is an explicit opt-in: absent it, the demo
keeps its original filesystem backend. Once selected, missing configuration fails
instead of silently falling back to ephemeral local storage.

**Uploads remain disabled in the Render demo.** This integration supplies persistent
storage, not an antivirus service. Do not enable uploads or clear the scan
requirement until the scanning integration is ready. Existing-object scans now
stage either local or remote files in private temporary files, but still require a
local ClamAV scanner. Orphan cleanup uses remote object timestamps and paginated
listings when Supabase is selected; run the report before using `--delete`.

Switching backends does not migrate old files. The current demo has no uploaded
documents. For an installation with existing documents, copy bytes under their
original database storage keys to the private bucket, verify sizes and hashes,
and test authorized and denied downloads before switching. Use a maintenance
window so no writes occur during that copy.

The backup command already reads file streams through Django's storage API and
therefore supports remote documents. For a recovery drill, restore the matching
dump and files to the isolated local filesystem setup described below. A live
Supabase restore additionally requires uploading those files under the same keys
to an empty private recovery bucket and selecting that bucket in the isolated app;
never restore over the live bucket without a reviewed recovery procedure.

### Local filesystem and scanner

- Set `DJANGO_PRIVATE_MEDIA_ROOT` to a persistent directory writable only by the
  application account. Serve only `STATIC_ROOT` through the web server. Use the host's
  private temporary storage for Django's staged uploads. Limit multipart requests
  at the reverse proxy to 10,551,296 bytes.
- Install ClamAV and configure `clamd` with a local Unix socket accessible to the
  application account. Set `DJANGO_CLAMDSCAN_PATH` to the absolute path of
  `clamdscan`. Keep the daemon and its signatures updated. Enable
  `AlertExceedsMax yes` and configure `MaxFileSize` and `MaxScanSize` to cover
  the application's 10 MiB files and up to 40 MiB of expanded DOCX content. Set
  the worker and upstream timeouts to accommodate the application's 30-second scan
  limit plus upload and validation time.
- Uploads stay in a private temporary file until validation and scanning succeed.
  A detection rejects the upload. An unavailable scanner, timeout, or scan error
  returns a retryable response and leaves no downloadable file. Use
  `scan_existing_documents` to verify existing local or migrated files before
  serving them in hosted mode. Files missing from storage or failing the scan
  stay blocked.
- Run `uv run python manage.py cleanup_orphan_documents` to count generated files
  older than 24 hours without a matching document row. Pass `--delete` to remove
  them. This also preserves archived files. Let the host clean up stale temporary
  files after interrupted uploads.

[OWASP file upload guidance](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)
[ClamAV scanner setup](https://docs.clamav.net/manual/Usage/Scanning.html)

## Backup and recovery

Install `pg_dump` and `pg_restore` compatible with the database version. Run the
backup command with your normal Django settings and an existing restricted backup
destination, ideally on encrypted storage with access limited to backup operators.

```sh
uv run python manage.py backup_lexflow /path/to/private/backups
```

Each completed backup directory contains `database.dump`, `documents.tar`, and
`manifest.json` with table counts and SHA-256 checksums.
The command obtains both from the same PostgreSQL snapshot and checks that each
referenced file exists at the recorded size. Keep both files together. Schedule the
command using your deployment's backup scheduler and test restoration before relying
on the backup. [PostgreSQL pg_dump documentation](https://www.postgresql.org/docs/current/app-pgdump.html)

To verify a backup, use a fresh recovery database and an empty private media directory.
Restore the database with `pg_restore --exit-on-error --no-owner --dbname recovery_db database.dump`
using the appropriate PostgreSQL connection variables. Extract the matching, trusted
`documents.tar` with `umask 077` and `tar -xf documents.tar -C /path/to/recovery/private-media`.
Configure the isolated recovery app to use those two restored locations. Check document
downloads for both active and archived records with an authorized member and confirm
a copied link fails for a different user before reopening service.


### Automated restore drill

The shared check runs [RecoveryTests](../tests/test_recovery.py) with compatible
`pg_dump` and `pg_restore` on PATH. It backs up isolated synthetic records and
private files, restores them into a uniquely named temporary PostgreSQL database
and empty media directory, compares SHA-256 hashes, verifies linked relationships,
and checks authorized/unauthorized active and archived downloads. The recovery
database is dropped in `finally`; the development database and files are not
restored over. See [test results](test-results.md) for the latest evidence and
production recovery limitations.

For private hosted credential prompts and an isolated verification command, see
the [sharing and updates runbook](sharing-and-updates.md). Hosted Supabase exports
use `--schema public` to back up the application's schema separately from managed
platform schemas. Keep the database dump, document archive, and manifest together.
