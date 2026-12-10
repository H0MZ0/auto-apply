import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base
from app.profile import Fact, Profile, read_profile, save_profile


def test_profile_roundtrip_and_stale_revision():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        assert read_profile(session).revision == 0
        profile = Profile(facts=[Fact(kind="skill", value="Python", verified=True)])
        stored = save_profile(profile, session)
        assert stored.revision == 1
        assert read_profile(session) == stored
        with pytest.raises(HTTPException) as duplicate:
            save_profile(profile, session)
        assert duplicate.value.status_code == 409
        updated = save_profile(stored, session)
        assert updated.revision == 2
        with pytest.raises(HTTPException) as stale:
            save_profile(stored, session)
        assert stale.value.status_code == 409


def test_profile_rejects_duplicate_facts_and_invalid_preferences():
    with pytest.raises(ValidationError):
        Profile(facts=[Fact(kind="skill", value="Git"), Fact(kind="skill", value="git")])
    with pytest.raises(ValidationError):
        Profile.model_validate({"preferences": {"minimum_months": 7}})
