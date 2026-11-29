"""Export the hosted application database and referenced documents without saving credentials."""

import argparse
import getpass
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

REPO = Path(__file__).resolve().parents[1]


def value(source, name, label, *, default="", secret=False):
    if result := source.get(name):
        return result
    prompt = f"{label}" + (f" [{default}]" if default else "") + ": "
    result = (getpass.getpass(prompt) if secret else input(prompt)).strip() or default
    if not result:
        raise ValueError(f"{name} is required.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="Optional existing hosted environment file.")
    parser.add_argument("--destination", type=Path, default=REPO / "backups")
    parser.add_argument(
        "--verify", action="store_true", help="Restore into a disposable local cluster."
    )
    args = parser.parse_args()
    try:
        if args.env_file and not args.env_file.is_file():
            raise ValueError("The hosted environment file does not exist.")
        source = dotenv_values(args.env_file, interpolate=False) if args.env_file else {}
        host = value(source, "POSTGRES_HOST", "Supabase DB host (direct or session pooler)")
        if not host.endswith((".supabase.co", ".supabase.com")):
            raise ValueError("Hosted backup requires a Supabase host; the local .env was not used.")
        env = {
            **os.environ,
            "POSTGRES_HOST": host,
            "POSTGRES_PORT": value(source, "POSTGRES_PORT", "Database port", default="5432"),
            "POSTGRES_DB": value(source, "POSTGRES_DB", "Database name", default="postgres"),
            "POSTGRES_USER": value(source, "POSTGRES_USER", "Full database username"),
            "POSTGRES_PASSWORD": value(
                source, "POSTGRES_PASSWORD", "Database password", secret=True
            ),
            "POSTGRES_SSLMODE": "require",
        }
        with psycopg.connect(
            host=host,
            port=env["POSTGRES_PORT"],
            dbname=env["POSTGRES_DB"],
            user=env["POSTGRES_USER"],
            password=env["POSTGRES_PASSWORD"],
            sslmode="require",
            connect_timeout=10,
            options="-c default_transaction_read_only=on -c statement_timeout=10000",
        ) as database:
            with database.cursor() as cursor:
                cursor.execute("SHOW server_version_num")
                major = int(cursor.fetchone()[0]) // 10000
                cursor.execute("SELECT COUNT(*) FROM public.documents_document")
                document_count = cursor.fetchone()[0]
        candidates = [shutil.which("pg_dump")]
        candidates += [
            f"{prefix}/opt/postgresql@{major}/bin/pg_dump"
            for prefix in ("/opt/homebrew", "/usr/local")
        ]
        for candidate in candidates:
            if candidate and Path(candidate).is_file():
                version = subprocess.run(
                    [candidate, "--version"], capture_output=True, text=True, check=True
                )
                match = re.search(r"PostgreSQL\) (\d+)", version.stdout)
                if match and match.group(1) == str(major):
                    env["PATH"] = str(Path(candidate).parent) + os.pathsep + env["PATH"]
                    break
        else:
            raise ValueError(
                f"Install PostgreSQL {major} tools first: brew install postgresql@{major}"
            )
        env.update(
            DJANGO_SETTINGS_MODULE="config.settings.render_demo",
            DJANGO_SECRET_KEY=secrets.token_urlsafe(64),
            DJANGO_ALLOWED_HOSTS="localhost",
            DJANGO_CSRF_TRUSTED_ORIGINS="https://localhost",
            DJANGO_DOCUMENT_STORAGE="filesystem",
        )
        if document_count:
            for name, label, default, secret in (
                ("SUPABASE_STORAGE_BUCKET", "Private bucket name", "lexflow-documents", False),
                ("SUPABASE_S3_ENDPOINT_URL", "Supabase S3 HTTPS endpoint", "", False),
                ("SUPABASE_S3_REGION", "S3 region", "", False),
                ("SUPABASE_S3_ACCESS_KEY_ID", "S3 access key ID", "", True),
                ("SUPABASE_S3_SECRET_ACCESS_KEY", "S3 secret access key", "", True),
            ):
                env[name] = value(source, name, label, default=default, secret=secret)
            env["DJANGO_DOCUMENT_STORAGE"] = "supabase"
        destination = args.destination.resolve()
        destination.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination.chmod(0o700)
        os.umask(0o077)
        result = subprocess.run(
            [
                sys.executable,
                "manage.py",
                "backup_lexflow",
                str(destination),
                "--schema",
                "public",
                "--settings=config.settings.render_demo",
            ],
            cwd=REPO,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode:
            raise ValueError(
                "Hosted export failed. Check credentials, dump permissions, and storage settings."
            )
        prefix = "Backup written to "
        line = next(line for line in result.stdout.splitlines() if line.startswith(prefix))
        backup = Path(line.removeprefix(prefix))
        print(f"Hosted application backup saved privately to {backup}", flush=True)
        if args.verify:
            subprocess.run(
                [sys.executable, str(REPO / "scripts/verify_backup.py"), str(backup)],
                env=env,
                check=True,
            )
    except (ValueError, OSError, subprocess.SubprocessError, psycopg.Error) as exc:
        message = (
            str(exc)
            if isinstance(exc, ValueError)
            else "Backup failed. Check connectivity and credentials."
        )
        parser.exit(1, message + "\n")


if __name__ == "__main__":
    main()
