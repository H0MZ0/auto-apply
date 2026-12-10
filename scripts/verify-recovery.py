"""Exercise encrypted backup and isolated restore using only the disposable E2E database."""

import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app.backup import backup, pg_environment, restore
from app.db import get_engine
from app.gmail import GmailConnection
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.orm import Session


def run():
    with Session(get_engine()) as session:
        assert (
            session.scalar(text("select current_database()")) == "v2_pipeline_fixture"
        )
        cipher = Fernet(Fernet.generate_key())
        session.add(
            GmailConnection(
                provider="gmail",
                ciphertext=cipher.encrypt(b"fixture: recovery verification"),
                updated_at=datetime.now(UTC),
            )
        )
        session.commit()
        fingerprint = session.scalar(
            text("SELECT md5(string_agg(md5(content),',' ORDER BY id)) FROM documents")
        )
        counts = [
            session.scalar(text("select count(*) from " + table))
            for table in ["applications", "documents", "application_events"]
        ]
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder)
        key = directory / "identity"
        subprocess.run(
            ["age-keygen", "-o", str(key)], stderr=subprocess.DEVNULL, check=True
        )
        recipient = subprocess.check_output(
            ["age-keygen", "-y", str(key)], text=True
        ).strip()
        archive = backup(directory, recipient)
        target = "v2_restore_fixture"
        restore(archive, key, target)
        result = (
            subprocess.check_output(
                [
                    "psql",
                    "-XAt",
                    "-d",
                    target,
                    "-c",
                    "select (select count(*) from applications),(select count(*) from documents),(select count(*) from application_events), paused,auto_authorized from application_control where id=1",
                ],
                env=pg_environment(),
                text=True,
            )
            .strip()
            .split("|")
        )
        assert list(map(int, result[:3])) == counts and result[3:] == ["t", "f"]

        def scalar(sql):
            return subprocess.check_output(
                ["psql", "-XAt", "-d", target, "-c", sql],
                env=pg_environment(),
                text=True,
            ).strip()

        assert fingerprint == scalar(
            "SELECT md5(string_agg(md5(content),',' ORDER BY id)) FROM documents"
        )
        sealed = bytes.fromhex(
            scalar(
                "SELECT encode(ciphertext,'hex') FROM gmail_connections WHERE provider='gmail'"
            )
        )
        assert cipher.decrypt(sealed) == b"fixture: recovery verification"
    print(
        "Encrypted snapshot restored into separate database; materials, history and paused controls verified"
    )


if __name__ == "__main__":
    assert os.environ.get("DRY_RUN") == "true"
    run()
