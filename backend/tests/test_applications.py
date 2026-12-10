import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.applications.models import Application
from app.applications.tracking import ChangeStatus, change_status, events
from app.db import Base
from app.discovery.models import Posting
from app.documents import Document

assert Document.metadata is Posting.metadata is Base.metadata


def test_audit_trail_and_manual_transition_guards():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        item = Application(
            url_hash="fixture",
            url="https://example.org/job",
            title="Intern",
            company="Example",
            status="draft",
        )
        session.add(item)
        session.commit()
        with pytest.raises(HTTPException) as exc:
            change_status(
                item.id,
                ChangeStatus(status="approved", evidence="Not available in this path"),
                session,
            )
        assert exc.value.status_code == 409
        assert change_status(
            item.id, ChangeStatus(status="submitted", evidence="Sent separately"), session
        ).submitted_at
        assert (
            change_status(
                item.id, ChangeStatus(status="interview", evidence="Invitation received"), session
            ).status
            == "interview"
        )
        assert [event.status for event in events(item.id, session)] == ["submitted", "interview"]
