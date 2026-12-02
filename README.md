# LexFlow

LexFlow is a law firm case management prototype for client intake, case teams, private documents, tasks, and deadlines.

## Local setup

Install Git, Python 3.12, uv 0.12.15, and Docker with the Compose plugin. Start Docker before running these commands. On Windows, use WSL2.

```sh
git clone https://github.com/ynguyen0/cmpe-272-project.git
cd cmpe-272-project
uv sync --locked
uv run python scripts/init_env.py
docker compose up -d --wait db
uv run python manage.py migrate
uv run python manage.py seed_demo
uv run python manage.py runserver
```

If you already have a local `.env`, skip `init_env.py`. Open [LexFlow locally](http://127.0.0.1:8000/) and sign in with the `LEXFLOW_DEMO_PASSWORD` from your `.env`.

- `attorney.a@example.test` can view the seeded Alpha case, its clients, documents, and work.
- `staff.a@example.test` can view Alpha and update tasks assigned to Staff A.
- `admin@example.test` can manage users from **Accounts**. Local password-reset emails are written to `.dev-email/`.

## Features and implementation

| Feature | How it works |
| --- | --- |
| Dashboard and search | Search cases and clients and view overdue or upcoming work and recent activity within your access scope. |
| Clients and cases | Register clients, link them to cases, assign case teams, and manage case status. Unfinished tasks and pending deadlines block closure. |
| Documents and work | Upload, download, and archive private documents. Assign and track tasks, and resolve or reopen deadlines. |
| Accounts and audit | Manage roles and account status, recover passwords, and review append-only audit history with an explicit grant. |

LexFlow is a single Django 5.2 application with server-rendered templates, vendored Bootstrap CSS, and PostgreSQL 16. Server-side policies enforce role permissions and active case membership, including on direct document downloads. Transactional writes and revision checks protect record updates. Documents use private storage, with a local filesystem backend and optional Supabase storage.

See the [database design](docs/database-design.md), [document operations guide](docs/document-operations.md), and [hosted demo runbook](docs/sharing-and-updates.md).

## Functional tests

With local PostgreSQL running, install Chromium and run the Playwright suite. Django starts a temporary test server and creates a separate test database and private file directory.

```sh
uv run --locked playwright install chromium
uv run --locked python manage.py test tests.browser --settings=config.settings.test --noinput --verbosity 2
```

On Linux or WSL2, use `uv run --locked playwright install --with-deps chromium` if Chromium needs system libraries. Run `sh scripts/check.sh` for the full CI checks, including the backup and restore test. Put PostgreSQL 16's `pg_dump` and `pg_restore` on your PATH for that test.

Playwright covers account creation and recovery, client intake, case lifecycle, private uploads and downloads, task and deadline transitions, access revocation, and audit filtering. See the [browser tests](tests/browser/) and [test history](docs/test-results.md).

**Local verification on November 29, 2026.** All 10 Chromium tests and 219 Django tests passed against PostgreSQL 16.

![Excerpt of Django test runner output listing all 10 Chromium tests as passed](docs/screenshots/functional-test-results.png)

<details>
<summary>Browser screenshots from the release workflow</summary>

The case closes after the task is done and the deadline is cancelled. After Staff A is removed from the team, their copied document URL returns HTTP 404.

![Closed case showing the linked client, uploaded document, completed task, and cancelled deadline](docs/screenshots/case-closed.png)

![Page unavailable after a former case member opens a copied private download link](docs/screenshots/access-revoked.png)

</details>

## Credits

Illustrations by Mary Amato on [Notioly](https://www.notioly.com/).
