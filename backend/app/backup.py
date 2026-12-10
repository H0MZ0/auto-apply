import argparse
import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy.orm import Session

from app.db import get_engine
from app.operations import record


def pg_environment() -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "PGHOST": os.getenv("POSTGRES_HOST", "localhost"),
        "PGPORT": os.getenv("POSTGRES_PORT", "5432"),
        "PGDATABASE": os.getenv("POSTGRES_DB", "internship"),
        "PGUSER": os.getenv("POSTGRES_USER", "internship"),
        "PGPASSWORD": os.environ["POSTGRES_PASSWORD"],
        "PGCONNECT_TIMEOUT": "10",
    }


def backup(directory: Path, recipient: str) -> Path:
    if not re.fullmatch(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58,80}", recipient):
        raise ValueError("Set a valid age public recipient")
    destination = directory / f"internship-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.dump.age"
    with NamedTemporaryFile(
        dir=directory, prefix=".backup-", suffix=".tmp", delete=False
    ) as output:
        temporary = Path(output.name)
        try:
            with subprocess.Popen(
                ["pg_dump", "--format=custom", "--no-owner", "--no-privileges"],
                stdout=subprocess.PIPE,
                env=pg_environment(),
            ) as dump:
                try:
                    subprocess.run(
                        ["age", "--encrypt", "--recipient", recipient],
                        stdin=dump.stdout,
                        stdout=output,
                        check=True,
                        timeout=1800,
                    )
                    if dump.wait(timeout=30):
                        raise RuntimeError("pg_dump failed")
                finally:
                    if dump.poll() is None:
                        dump.kill()
            os.fsync(output.fileno())
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
    return destination


def scheduled_backup() -> None:
    recipient = os.getenv("BACKUP_AGE_RECIPIENT", "")
    if not recipient:
        return
    try:
        os.umask(0o077)
        directory = Path(os.getenv("BACKUP_DIRECTORY", "/backups"))
        keep = max(2, min(365, int(os.getenv("BACKUP_KEEP", "14"))))
        destination = backup(directory, recipient)
        copy_dir = os.getenv("BACKUP_COPY_DIRECTORY")
        if copy_dir:
            target_dir = Path(copy_dir)
            if not target_dir.is_dir() or target_dir.resolve() == directory.resolve():
                raise ValueError("Configure a separate mounted backup copy directory")
            with NamedTemporaryFile(dir=target_dir, delete=False) as out:
                temp_copy = Path(out.name)
            try:
                shutil.copyfile(destination, temp_copy)
                with destination.open("rb") as original, temp_copy.open("rb+") as copied:
                    if (
                        file_digest(original, "sha256").digest()
                        != file_digest(copied, "sha256").digest()
                    ):
                        raise IOError("Encrypted copy checksum mismatch")
                    os.fsync(copied.fileno())
                temp_copy.replace(target_dir / destination.name)
            finally:
                temp_copy.unlink(missing_ok=True)
            with Session(get_engine()) as session:
                record(
                    session,
                    "backup_copy",
                    "Encrypted archive copied to configured mount and checksum verified",
                )
                session.commit()
        for outdated in sorted(directory.glob("internship-*.dump.age"), reverse=True)[keep:]:
            if outdated != destination:
                outdated.unlink()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        with Session(get_engine()) as session:
            record(session, "backup", "Encrypted backup did not complete", level="error")
            session.commit()
        raise
    with Session(get_engine()) as session:
        record(session, "backup", f"Created encrypted backup {destination.name}")
        session.commit()


RECOVERY_SQL = """
BEGIN;
TRUNCATE owner_sessions, oauth_states, login_windows;
UPDATE application_control SET auto_authorized = false, paused = true;
WITH changed AS (
  UPDATE applications SET status = 'uncertain' WHERE status = 'sending' RETURNING id
)
INSERT INTO application_events (application_id, status, actor, detail)
SELECT id, 'uncertain', 'restore', 'Interrupted attempt restored with delivery unconfirmed' FROM changed;
UPDATE telegram_deliveries SET state = 'uncertain' WHERE state IN ('pending', 'sending');
COMMIT;
"""


def restore(archive: Path, key: Path, target: str) -> None:
    environment = pg_environment()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", target) or target in {
        environment["PGDATABASE"],
        "postgres",
        "template0",
        "template1",
    }:
        raise ValueError("Choose a separate new database name")
    # Authenticate the archive before creating the target. Restore streams plaintext
    # directly into PostgreSQL and leaves the current database untouched on failure.
    decrypt = ["age", "--decrypt", "--identity", str(key), str(archive)]
    subprocess.run(decrypt, stdout=subprocess.DEVNULL, check=True, timeout=1800)
    subprocess.run(["createdb", "--", target], env=environment, check=True, timeout=30)
    with subprocess.Popen(decrypt, stdout=subprocess.PIPE) as output:
        try:
            subprocess.run(
                [
                    "pg_restore",
                    "--exit-on-error",
                    "--single-transaction",
                    "--no-owner",
                    "--no-privileges",
                    "--dbname",
                    target,
                ],
                stdin=output.stdout,
                env=environment,
                check=True,
                timeout=1800,
            )
            if output.wait(timeout=30):
                raise RuntimeError("Backup decryption did not complete")
        finally:
            if output.poll() is None:
                output.kill()
    subprocess.run(
        ["psql", "--no-psqlrc", "--set", "ON_ERROR_STOP=1", "--dbname", target],
        input=RECOVERY_SQL.encode(),
        env=environment,
        check=True,
        timeout=60,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("create")
    restore_parser = actions.add_parser("restore")
    restore_parser.add_argument("archive", type=Path)
    restore_parser.add_argument("identity", type=Path)
    restore_parser.add_argument("target")
    args = parser.parse_args()
    if args.action == "create":
        if not os.getenv("BACKUP_AGE_RECIPIENT"):
            parser.error("Configure BACKUP_AGE_RECIPIENT")
        scheduled_backup()
    else:
        restore(args.archive, args.identity, args.target)


if __name__ == "__main__":
    main()
