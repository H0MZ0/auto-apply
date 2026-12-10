"""PostgreSQL workflow fixture, invoked only in a new E2E database."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from app.ai import service as ai
from app.applications import delivery
from app.applications.forms import FormRequest, preview_form
from app.applications.models import Application, ApplicationControl, PreparationResult
from app.applications.preparation import prepare_next
from app.applications.submission import application_materials, approve
from app.applications.tracking import application_detail, create_application
from app.db import get_engine
from app.discovery.matching import Verification, list_internships, verify_listing
from app.discovery.models import CompanySource, Posting, PostingHistory
from app.discovery.service import save_postings, scan_source
from app.documents import Document
from app.followups import FollowUp, prepare_due, send_followup
from app.inbox import SentHistory, collect_replies, import_sent
from app.profile import Fact, Profile, read_profile, save_profile
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session


def run():
    engine = get_engine()
    with Session(engine) as session:
        assert (
            session.scalar(text("select current_database()")) == "v2_pipeline_fixture"
        )
        assert session.scalar(select(func.count()).select_from(Application)) == 0
        flags = session.get(ApplicationControl, 1)
        flags.preparation_enabled = True
        save_profile(
            Profile(
                facts=[
                    Fact(kind=k, value=v, verified=True)
                    for k, v in [
                        ("name", "Fixture Owner"),
                        ("email", "owner@example.org"),
                        ("skill", "Python"),
                    ]
                ]
            ),
            session,
        )
        board = CompanySource(
            kind="ashby",
            key="example",
            company="Example Fixture",
            enabled=True,
            official_domain="example.org",
        )
        session.add(board)
        session.commit()

        def fetch(_client, _url, params):
            return {
                "jobs": [
                    {
                        "id": "one",
                        "jobUrl": "https://jobs.ashbyhq.com/example/one",
                        "title": "Backend internship",
                        "workplaceType": "Remote",
                        "location": "Remote - Morocco",
                        "descriptionPlain": "Paid internship. Duration: 4 months. Python. Send your CV to careers@example.org.",
                    }
                ]
            }

        with patch("app.discovery.ats.fetch_json", fetch):
            assert scan_source(session, board.kind, board.key) == 1
        assert prepare_next(session)
        assert not prepare_next(session)
        result = session.scalar(select(PreparationResult))
        assert result.status == "awaiting_review", result.detail
        item = session.get(Application, result.application_id)
        assert (
            item.status == "pending_review" and item.recipient == "careers@example.org"
        )
        assert session.scalar(select(func.count()).select_from(Document)) == 2
        posting = session.get(Posting, item.posting_id)
        verify_listing(
            posting.id,
            Verification(
                source_revision=posting.revision(),
                paid=True,
                evidence_url=posting.internship().url,
                evidence="Published paid internship",
            ),
            session,
        )
        approve(item.id, session)
        # The network transport remains disabled even when the policy is overridden for fixture sends.
        with (
            patch.object(
                delivery.DeliveryPolicy,
                "load",
                return_value=delivery.DeliveryPolicy(False, False, 90, 10),
            ),
            patch.object(
                delivery.gmail.GmailConfig,
                "load",
                return_value=SimpleNamespace(owner_email="owner@example.org"),
            ),
            patch.object(delivery.gmail, "access_token", return_value="fixture"),
        ):
            template = posting.internship()
            for suffix, expected in (
                ("accepted", "submitted"),
                ("ambiguous", "uncertain"),
            ):
                fixture = template.model_copy(
                    update={
                        "external_id": suffix,
                        "title": f"Backend internship {suffix}",
                    }
                )
                fixture = type(template).model_validate(
                    {
                        **fixture.model_dump(),
                        "url": f"https://jobs.ashbyhq.com/example/{suffix}",
                    }
                )
                new_id = save_postings(session, [fixture])[0]
                while prepare_next(session):
                    pass
                candidate = session.scalar(
                    select(Application).where(Application.posting_id == new_id)
                )
                assert candidate.status == "pending_review"
                approve(candidate.id, session)
                with patch.object(
                    delivery,
                    "send_and_verify",
                    return_value=("message1", "thread1"),
                    side_effect=httpx.ReadTimeout("fixture")
                    if expected == "uncertain"
                    else None,
                ) as transport:
                    assert (
                        delivery.dispatch(session, candidate.id, automatic=False).status
                        == expected
                    )
                    try:
                        delivery.dispatch(session, candidate.id, automatic=False)
                    except HTTPException as exc:
                        assert exc.status_code == 409
                    else:
                        raise AssertionError("Duplicate delivery permitted")
                    assert transport.call_count == 1
                session.rollback()
            reply = {
                "id": "thread1",
                "messages": [
                    {
                        "id": "r1",
                        "labelIds": ["INBOX"],
                        "internalDate": "1700000000000",
                        "payload": {
                            "headers": [
                                {
                                    "name": "Subject",
                                    "value": "We received your application",
                                }
                            ]
                        },
                    }
                ],
            }
            with patch.object(delivery.gmail, "api_get", return_value=reply):
                assert collect_replies(session, None, "fixture") == 1
                linked = session.scalar(
                    select(Application).where(Application.gmail_thread_id == "thread1")
                )
                assert linked.status == "submitted"
                reply["messages"][0].update(
                    id="r2",
                    payload={
                        "headers": [
                            {"name": "Subject", "value": "Interview invitation"}
                        ]
                    },
                )
                assert (
                    collect_replies(session, None, "fixture") == 1
                    and linked.status == "replied"
                )
        # Preparing other rows saw the changed owner review. Explicitly renew approval on this package.
        approve(item.id, session)
        old_version = posting.material_version
        board.last_attempt_at = None
        session.commit()
        with patch(
            "app.discovery.ats.fetch_json", side_effect=ValueError("incomplete")
        ):
            try:
                scan_source(session, board.kind, board.key)
            except ValueError:
                pass
            else:
                raise AssertionError("Incomplete scan reported success")
        assert posting.active and board.failure_streak == 1
        board.last_attempt_at = None
        session.commit()

        def unpaid(*args):
            response = fetch(*args)
            response["jobs"][0]["descriptionPlain"] = response["jobs"][0][
                "descriptionPlain"
            ].replace("Paid", "Unpaid")
            return response

        with patch("app.discovery.ats.fetch_json", unpaid):
            assert scan_source(session, board.kind, board.key) == 1
        assert posting.material_version == old_version + 1
        assert (
            session.scalar(
                select(func.count())
                .select_from(PostingHistory)
                .where(PostingHistory.posting_id == posting.id)
            )
            == 1
        )
        with patch.object(
            delivery.DeliveryPolicy,
            "load",
            return_value=delivery.DeliveryPolicy(False, False, 90, 10),
        ):
            try:
                delivery.dispatch(session, item.id, automatic=False)
            except HTTPException as exc:
                assert exc.status_code == 422 and "Unpaid" in exc.detail, exc.detail
            else:
                raise AssertionError("Stale approval passed")
        session.rollback()
        try:
            preview_form(item.id, FormRequest(cv_id=item.cv_id), session)
        except HTTPException as exc:
            assert exc.status_code == 422
        else:
            raise AssertionError("Stale form preparation passed")
        assert prepare_next(session)
        assert "Unpaid" in session.get(PreparationResult, posting.id).detail
        session.commit()

        board.last_attempt_at = None
        session.commit()
        with patch("app.discovery.ats.fetch_json", return_value={"jobs": [None]}):
            assert scan_source(session, board.kind, board.key) == 0
        assert posting.active and "malformed" in board.last_error

        # Replicate the >100-row starvation regression under the real PostgreSQL queue selector.
        flags.auto_authorized = True
        flags.paused = False
        for index in range(101):
            url = f"https://example.org/fixture/{index}"
            session.add(
                Application(
                    url=url,
                    url_hash=sha256(url.encode()).hexdigest(),
                    title=f"Fixture {index}",
                    company="Fixture queue",
                    status="approved",
                )
            )
        session.commit()
        last = session.scalar(select(func.max(Application.id)))
        visited = []

        def preflight(db, app_id, *, automatic):
            assert automatic
            if app_id != last:
                raise HTTPException(422, "Missing fixture eligibility")
            visited.append(app_id)

        with (
            patch.object(
                delivery.DeliveryPolicy,
                "load",
                return_value=delivery.DeliveryPolicy(False, True, 90, 10),
            ),
            patch.object(delivery, "dispatch", preflight),
        ):
            delivery.process_applications()
            delivery.process_applications()
            assert visited == [last]
        flags.auto_authorized = False
        session.commit()

        # Cold and warm query timing includes PostgreSQL, profile load, ordering and page selection.
        synthetic = [
            type(template).model_validate(
                {
                    **template.model_dump(),
                    "external_id": f"bench-{i}",
                    "url": f"https://jobs.ashbyhq.com/example/bench-{i}",
                }
            )
            for i in range(500)
        ]
        save_postings(session, synthetic)
        timings = []
        for _ in range(2):
            started = perf_counter()
            page = list_internships(session, q="", status=None, limit=30, offset=0)
            assert len(page) == 30
            timings.append(round((perf_counter() - started) * 1000))
        print(
            f"500 synthetic postings, first/repeated ranked page: {timings[0]}/{timings[1]} ms"
        )

        first_id = item.id
        for i in range(110):
            url = f"https://history.example/role/{i}"
            session.add(
                Application(
                    url=url,
                    url_hash=sha256(url.encode()).hexdigest(),
                    company="Past",
                    title="History",
                    status="withdrawn",
                )
            )
        session.commit()
        assert session.scalar(select(func.count()).select_from(Application)) > 200
        assert application_detail(first_id, session).id == first_id

        assert prepare_next(session)
        prepared = session.scalar(
            select(Application)
            .where(Application.status == "pending_review")
            .order_by(Application.id.desc())
        )
        key = prepared.id
        duplicate = {
            "url": prepared.url + "/application",
            "url_hash": "b" * 64,
            "title": prepared.title,
            "company": prepared.company,
            "status": "submitted",
        }
        assert (
            create_application(
                session,
                duplicate,
                "history",
                "Same official ATS vacancy through another channel",
            )
            is None
        )
        session.commit()
        flags.auto_authorized = True
        session.commit()
        fixture_policy = delivery.DeliveryPolicy(False, True, 90, 100)
        with patch.object(delivery.DeliveryPolicy, "load", return_value=fixture_policy):
            try:
                delivery.dispatch(session, key, automatic=True)
            except HTTPException as exc:
                assert exc.status_code == 409
            else:
                raise AssertionError("Unauthorized pending package")
            approve(key, session)
            prepared.manual_only = True
            session.commit()
            try:
                delivery.dispatch(session, key, automatic=True)
            except HTTPException as exc:
                assert exc.status_code == 422 and "manual-only" in exc.detail
            else:
                raise AssertionError("Autonomous manual-only attempt")
            with (
                patch.object(
                    delivery.gmail.GmailConfig,
                    "load",
                    return_value=SimpleNamespace(owner_email="owner@example.org"),
                ),
                patch.object(
                    delivery.gmail,
                    "access_token",
                    side_effect=delivery.gmail.GmailUnavailable("expired grant"),
                ),
            ):
                try:
                    delivery.dispatch(session, key, automatic=False)
                except HTTPException as exc:
                    assert (
                        exc.status_code == 503
                        and session.get(Application, key).status == "approved"
                    )
                else:
                    raise AssertionError("Expired grant passed")
        # Race two sessions through the actual locked transition; no network requests are allowed.
        session.rollback()

        def compete(_):
            with Session(engine) as concurrent:
                try:
                    return delivery.dispatch(concurrent, key, automatic=False).status
                except HTTPException as exc:
                    assert exc.status_code == 409
                    return "blocked"

        with (
            patch.object(delivery.DeliveryPolicy, "load", return_value=fixture_policy),
            patch.dict(os.environ, {"AUTO_APPLY_COMPANY_LIMIT": "10"}),
            patch.object(
                delivery.gmail.GmailConfig,
                "load",
                return_value=SimpleNamespace(owner_email="owner@example.org"),
            ),
            patch.object(delivery.gmail, "access_token", return_value="fixture"),
            patch.object(
                delivery, "send_and_verify", return_value=("race-msg", "race-thread")
            ) as transport,
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            assert sorted(pool.map(compete, range(2))) == ["blocked", "submitted"]
            assert transport.call_count == 1
        assert (
            create_application(session, duplicate, "history", "Already submitted")
            is None
        )
        interrupted = session.get(Application, last)
        interrupted.status = "sending"
        interrupted.send_started_at = datetime.now(UTC) - timedelta(minutes=15)
        session.commit()
        delivery.process_applications()
        session.expire_all()
        assert interrupted.status == "uncertain"
        # A single unambiguous Sent history record can be imported. Earlier submission claims stay unique.
        past = session.scalar(select(Posting).where(Posting.external_id == "bench-430"))
        message = {
            "id": "history1",
            "threadId": "import-thread",
            "labelIds": ["SENT"],
            "internalDate": "1700000000000",
            "payload": {
                "headers": [
                    {
                        "name": "Subject",
                        "value": "Application - " + past.internship().title,
                    },
                    {"name": "From", "value": "owner@example.org"},
                    {"name": "To", "value": "careers@example.org"},
                ]
            },
        }
        with (
            patch.object(delivery.gmail, "access_token", return_value="fixture"),
            patch.object(
                delivery.gmail.GmailConfig,
                "load",
                return_value=SimpleNamespace(owner_email="owner@example.org"),
            ),
            patch.object(delivery.gmail, "api_get", return_value=message),
        ):
            imported = import_sent(
                SentHistory(posting_id=past.id, message_id="history1"), session
            )
            assert session.get(Application, imported["application_id"]).manual_only
            try:
                import_sent(
                    SentHistory(posting_id=past.id, message_id="history1"), session
                )
            except HTTPException as exc:
                assert exc.status_code == 409
            else:
                raise AssertionError("Duplicate Sent history")
            session.rollback()

        # Mock the approved follow-up after it becomes due. Repeated execution must make zero extra writes.
        prepared = session.get(Application, key)
        prepared.submitted_at = datetime.now(UTC) - timedelta(days=20)
        prepared.last_inbox_sync_at = datetime.now(UTC)
        session.commit()
        assert prepare_due(session) == 1
        proof = {
            "id": "race-thread",
            "messages": [
                {
                    "id": "race-msg",
                    "labelIds": ["SENT"],
                    "payload": {
                        "headers": [
                            {"name": "To", "value": prepared.recipient},
                            {"name": "Message-ID", "value": "<initial@example.org>"},
                            {"name": "Subject", "value": "Application"},
                        ]
                    },
                }
            ],
        }
        with (
            patch.object(delivery.DeliveryPolicy, "load", return_value=fixture_policy),
            patch.dict(os.environ, {"AUTO_APPLY_COMPANY_LIMIT": "10"}),
            patch.object(delivery.gmail, "access_token", return_value="fixture"),
            patch.object(
                delivery.gmail.GmailConfig,
                "load",
                return_value=SimpleNamespace(owner_email="owner@example.org"),
            ),
            patch.object(delivery.gmail, "api_get", return_value=proof),
            patch(
                "app.followups.send_and_verify",
                return_value=("follow-msg", "race-thread"),
            ) as transmission,
        ):
            assert send_followup(key, session, automatic=False).state == "accepted"
            try:
                send_followup(key, session, automatic=False)
            except HTTPException as exc:
                assert exc.status_code == 409
            assert (
                transmission.call_count == 1
                and session.get(FollowUp, key).provider_id == "follow-msg"
            )
        session.rollback()
        old_profile = read_profile(session)
        old_profile.facts.append(Fact(kind="skill", value="SQL", verified=True))
        save_profile(old_profile, session)
        try:
            application_materials(session, prepared)
        except HTTPException as exc:
            assert exc.status_code == 422
        else:
            raise AssertionError("Prior candidate profile passed material validation")
        limited_provider = SimpleNamespace(
            name="fixture",
            model="fixture",
            infer=lambda *args: (_ for _ in ()).throw(
                AssertionError("Unexpected inference")
            ),
        )
        with (
            patch.dict(os.environ, {"AI_DAILY_REQUEST_LIMIT": "0"}),
            patch.object(ai, "providers", return_value=[limited_provider]),
        ):
            assert (
                ai.infer(
                    session,
                    instructions="fixture",
                    data={},
                    schema={},
                    validate=lambda d: d,
                )
                is None
            )
            assert list_internships(session, q="", status=None, limit=1, offset=0)
        session.rollback()

        # Positive unattended branch, using exactly the same gates as the worker. External transport is mocked.
        fitted = read_profile(session)
        fitted.facts.extend(
            [
                Fact(kind="skill", value="Docker", verified=True),
                Fact(
                    kind="project",
                    value="Fixture service",
                    details="Python SQL Docker",
                    verified=True,
                ),
                Fact(
                    kind="screening_answer",
                    value="Python and SQL required",
                    details="Yes",
                    verified=True,
                ),
            ]
        )
        save_profile(fitted, session)
        flags = session.get(ApplicationControl, 1)
        flags.auto_authorized = True
        flags.paused = False
        source = CompanySource(
            kind="ashby",
            key="other",
            company="Other fixture",
            enabled=True,
            official_domain="other.example",
        )
        session.add(source)
        session.commit()
        strong = type(template).model_validate(
            {
                **template.model_dump(),
                "source": {"kind": "ashby", "key": "other", "company": "Other fixture"},
                "url": "https://jobs.ashbyhq.com/other/strong",
                "external_id": "strong",
                "title": "Backend internship",
                "description": "Paid internship. Duration: 4 months. Python and SQL required. Docker preferred. Send your CV to hiring@other.example.",
            }
        )
        # Use a routable-format reserved fixture domain accepted by EmailStr. External HTTP remains prohibited.
        strong = strong.model_copy(
            update={
                "description": strong.description.replace(
                    "other.example", "example.org"
                )
            }
        )
        source.official_domain = "example.org"
        pk = save_postings(session, [strong])[0]
        with patch.object(delivery.DeliveryPolicy, "load", return_value=fixture_policy):
            assert prepare_next(session)
            result = session.get(PreparationResult, pk)
            assert result and result.status == "auto_ready", (
                result.detail if result else "missing result"
            )
            with (
                patch.object(delivery.gmail, "access_token", return_value="fixture"),
                patch.object(
                    delivery.gmail.GmailConfig,
                    "load",
                    return_value=SimpleNamespace(owner_email="owner@example.org"),
                ),
                patch.object(
                    delivery,
                    "send_and_verify",
                    return_value=("auto-msg", "auto-thread"),
                ) as transport,
            ):
                assert (
                    delivery.dispatch(
                        session, result.application_id, automatic=True
                    ).status
                    == "submitted"
                )
                assert transport.call_count == 1
        flags.auto_authorized = False
        session.commit()

    def reserve(_):
        with Session(engine) as session:
            try:
                reserved = delivery.reserve_dispatch(session, 10, "Fixture Company")
            except HTTPException as exc:
                assert exc.status_code == 409
                return False
            if reserved:
                session.commit()
            return reserved

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(reserve, range(6))) == 2
    with Session(engine) as session:
        day_limit = session.scalar(text("SELECT MAX(attempts) FROM dispatch_usage")) + 1

    def reserve_last(index):
        with Session(engine) as session:
            ok = delivery.reserve_dispatch(
                session, day_limit, f"Separate fixture {index}"
            )
            if ok:
                session.commit()
            return ok

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(reserve_last, range(6))) == 1


if __name__ == "__main__":
    assert os.environ.get("DRY_RUN", "").lower() == "true"
    with patch.object(
        httpx.Client, "send", side_effect=AssertionError("Unexpected external HTTP")
    ):
        run()
    print(
        "PostgreSQL preparation, snapshot safety and concurrent company limits passed"
    )
