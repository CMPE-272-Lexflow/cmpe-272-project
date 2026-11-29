"""Restore a trusted LexFlow backup into a disposable, socket-only local cluster."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

import psycopg
from psycopg import sql

KEY = re.compile(r"cases/[1-9][0-9]*/[a-f0-9]{32}(?:_[a-zA-Z0-9]{7})?")


def verify(backup):
    manifest = json.loads((backup / "manifest.json").read_text())
    if manifest.get("format_version") != 1:
        raise ValueError("Unsupported backup manifest.")
    for name in ("database.dump", "documents.tar"):
        with (backup / name).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != manifest["files"][name]:
                raise ValueError("Backup checksum mismatch; restore was not attempted.")
    pg_ctl = shutil.which("pg_ctl")
    initdb = shutil.which("initdb")
    pg_restore = shutil.which("pg_restore")
    if not all((pg_ctl, initdb, pg_restore)):
        raise ValueError("Put matching PostgreSQL initdb, pg_ctl, and pg_restore tools on PATH.")
    # No hosted credentials are used. Restoration can only target this new cluster.
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    env["PGCONNECT_TIMEOUT"] = "5"
    with tempfile.TemporaryDirectory(prefix="lexflow-verify-", dir="/tmp") as directory:
        root = Path(directory)
        media = root / "media"
        media.mkdir(mode=0o700)
        seen = set()
        with tarfile.open(backup / "documents.tar") as archive:
            for member in archive:
                if not member.isfile() or not KEY.fullmatch(member.name) or member.name in seen:
                    raise ValueError("Unsafe or duplicate document entry in backup.")
                seen.add(member.name)
                expected = manifest["documents"][member.name]
                target = media / member.name
                target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                with archive.extractfile(member) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
                target.chmod(0o600)
                with target.open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").hexdigest()
                if target.stat().st_size != expected["size"] or digest != expected["sha256"]:
                    raise ValueError("Restored document differs from backup manifest.")
        if seen != set(manifest["documents"]):
            raise ValueError("Backup document entries do not match the manifest.")
        data = root / "pgdata"
        subprocess.run(
            [initdb, "-D", data, "-A", "trust", "-U", "lexflow_recovery"],
            env=env,
            check=True,
            capture_output=True,
            timeout=60,
        )
        subprocess.run(
            [
                pg_ctl,
                "-D",
                data,
                "-l",
                root / "postgres.log",
                "-o",
                f"-k {root} -c listen_addresses= -p 55439",
                "-w",
                "start",
            ],
            env=env,
            check=True,
            capture_output=True,
            timeout=60,
        )
        try:
            env.update(PGHOST=str(root), PGPORT="55439", PGUSER="lexflow_recovery")
            result = subprocess.run(
                [
                    pg_restore,
                    "--exit-on-error",
                    "--no-owner",
                    "--no-privileges",
                    "--clean",
                    "--if-exists",
                    "--dbname",
                    "postgres",
                    backup / "database.dump",
                ],
                env=env,
                capture_output=True,
                timeout=120,
            )
            if result.returncode:
                raise ValueError("Restore failed. Check PostgreSQL client/server major versions.")
            with psycopg.connect(
                host=str(root),
                port=55439,
                user="lexflow_recovery",
                dbname="postgres",
                connect_timeout=5,
                options="-c default_transaction_read_only=on",
            ) as restored:
                with restored.cursor() as cursor:
                    for table, expected in manifest["tables"].items():
                        cursor.execute(
                            sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(table))
                        )
                        if cursor.fetchone()[0] != expected:
                            raise ValueError(
                                "Restored database row counts do not match the backup."
                            )
                    cursor.execute("SELECT file, size FROM documents_document")
                    records = dict(cursor.fetchall())
                    if set(records) != seen:
                        raise ValueError("Restored document records do not match archived objects.")
                    if any(records[key] != manifest["documents"][key]["size"] for key in records):
                        raise ValueError(
                            "Restored document record sizes do not match archived objects."
                        )
        finally:
            subprocess.run(
                [pg_ctl, "-D", data, "-m", "fast", "-w", "stop"],
                env=env,
                check=True,
                capture_output=True,
                timeout=60,
            )
    print("Restore verified: table counts, document records, byte sizes, and SHA-256 hashes match.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "backup", type=Path, help="Trusted backup directory containing manifest.json."
    )
    args = parser.parse_args()
    try:
        verify(args.backup.resolve())
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, psycopg.Error):
        parser.exit(
            1, "Backup verification failed. Check file integrity and matching PostgreSQL tools.\n"
        )


if __name__ == "__main__":
    main()
