# Sharing the demo and updating it

Demo: https://lexflow-v6t1.onrender.com/

Use fictional records. Give viewers the role needed for the demonstration; share
test credentials privately, separately from the public URL. Do not put passwords,
API keys, database dumps, or private document archives in slides or source control.
Uploads stay disabled until a scanner is configured.

## Before a presentation or schema change

1. Export the hosted application database and referenced document objects together.
   Run this from a fresh Terminal in the repository:

   ```sh
   uv run python scripts/backup_hosted.py --verify
   ```

   The helper prompts for the Supabase database connection parameters and hides
   the password as you type. Use the direct connection, or the session pooler if
   your network needs IPv4; do not use the transaction pooler. It checks the server
   version and selects matching PostgreSQL tools from PATH or Homebrew. If needed,
   follow its `brew install postgresql@MAJOR` instruction and rerun. It never saves
   credentials. For an existing private hosted environment file, use
   `--env-file /absolute/path/to/.env.hosted`. A file pointing to localhost is
   rejected. Keep the normal development `.env` unchanged.

   When documents exist, the helper additionally asks for Supabase S3 credentials,
   endpoint, region, and private bucket name. Keep uploads and other writes paused
   during this export. Do not edit or delete objects directly in Supabase while a
   backup is running. The application database snapshot covers all referenced
   active and archived documents; extra unreferenced bucket objects are excluded.

2. Confirm the command reports both **backup saved** and **restore verified**.
   Backups go to ignored `backups/lexflow-*` directories with restricted filesystem
   permissions. Each contains `database.dump`, `documents.tar`, and `manifest.json`.
   The manifest includes table counts and SHA-256 checksums. Keep all three
   together. This exports the application's `public` schema, not Supabase's managed
   Auth/Storage schemas, users, project configuration, bucket policies, or keys.
   See [Supabase backup guidance](https://supabase.com/docs/guides/platform/backups).

3. Keep an additional private copy off this laptop, for example on an encrypted
   external drive or private backup service. The helper does not upload backups.
   Retain the pre-update backup until the new deployment has been checked.

4. The restore check starts a new local PostgreSQL cluster with TCP disabled,
   restores into that disposable cluster, and compares table counts, document
   records, sizes, and byte hashes. It stops and removes the cluster afterward;
   it cannot restore into the hosted database. To recheck a trusted backup later:

   ```sh
   # Put matching PostgreSQL initdb, pg_ctl, and pg_restore tools on PATH first.
   uv run python scripts/verify_backup.py backups/lexflow-TIMESTAMP-ID
   ```

   Checksums detect accidental corruption; they are not a signature proving a
   backup's origin. Only restore backups from trusted sources. The existing
   [recovery test](../tests/test_recovery.py) separately verifies case links and
   authorized/denied downloads using synthetic local records. A complete hosted
   recovery also needs the private bucket, credentials, and platform configuration.

## Presentation preflight

Do this about 10 minutes before sharing the screen:

1. Open Supabase and confirm the project is active. Resume it if paused, and wait
   until it is ready. Check the private bucket remains private if storage is enabled.
2. Warm the app and check liveness:

   ```sh
   uv run python scripts/check_deployment.py
   ```

3. Sign in through the hosted UI and open the dashboard and a case. This tests the
   database path; `/health` alone does not query Supabase.
4. Check the fictional demo records and date-sensitive overdue/upcoming panels.
   Dates do not reset automatically. Choose the account for the presentation and
   confirm its case membership. Test password recovery only with a real inbox and
   a configured email provider.
5. Keep the app tab open. Reopen and check it just before presenting if it has
   been idle. Free-tier cold starts and Supabase pausing remain platform limits.

## After every deployment

1. Confirm Render deployed the intended commit and reports the service as live.
   A GitHub CI pass and a Render deployment are separate checks.
2. Run `scripts/check_deployment.py` and confirm landing page and `/health` pass.
3. Sign out, sign in again, and confirm the expected dashboard.
4. Complete a fictional case workflow: search for Alpha, open it, check its client
   and team, assign a clearly labeled verification task to your own account, mark
   it Done, and reload the case to confirm it persisted. Keep this completed task
   as a verification record rather than deleting audit history.
5. With the other attorney account, confirm the unrelated case URL is blocked.
   Confirm uploads are unavailable until scanning is configured. Once enabled,
   additionally verify a scanned upload, authorized download, and denied download.
6. Record the date, deployed commit, tester, and pass/fail outcome. If a check
   fails, inspect sanitized Render logs and stop sharing that release. Render's
   code rollback does not undo migrations; restore data only through a reviewed
   recovery procedure after stopping writes.

## Verification record

Record only checks actually performed. A local restore drill is not a restore of
the current hosted database. A database-backed dashboard confirms the application
can reach Supabase; it does not establish all Supabase services' health.

| Date (Los Angeles) | Check | Result |
| --- | --- | --- |
| 2026-11-29 | Hosted export | Pending: current local `.env` targets localhost; hosted credentials must be entered privately or supplied through a separate local file. |
| 2026-11-29 | Hosted backup restore | Pending hosted export. |
| 2026-11-29 | Local synthetic recovery | Passed: exported the public schema and active/archived fixture documents, restored into a fresh socket-only PostgreSQL cluster, and matched row counts and file hashes. A corrupted dump was rejected before restore. |
| 2026-11-29 | Project checks | Passed: 219 application tests and 10 Chromium tests, dependency audit, format/lint, Django checks, and migration drift check. |
| 2026-11-29 | Live liveness and database access | Passed: landing page, `/health`, fresh sign-in, dashboard, and case search. Successful database-backed reads and task writes confirm the application database was reachable. Supabase dashboard status was not inspected. |
| 2026-11-29 | Live case workflow | Passed: created task #5 in Alpha, marked it Done as its assignee, and reloaded to verify persistence. Beta's attorney was denied Alpha's direct case URL. Upload-disabled notice verified. |
| 2026-11-29 | Deployed revision | Not exposed by the app; confirm the commit in the Render dashboard. No deployment was triggered by this verification. |
