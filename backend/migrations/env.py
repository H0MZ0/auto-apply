from alembic import context

from app.ai.chatgpt import Account, Installation
from app.ai.models import AICache, AIClaim, AIHealth, AIUsage
from app.applications.models import Application, ApplicationControl, ApplicationEvent, DispatchUsage
from app.auth import LoginWindow, OwnerSession
from app.db import Base, get_engine, job_table
from app.discovery.leads import FeedCursor, Lead
from app.discovery.models import CompanySource, Posting, PostingReview
from app.documents import Document
from app.followups import FollowUp
from app.gmail import GmailConnection, OAuthState
from app.inbox import AlertImport, InboxMessage
from app.notifications import TelegramDelivery
from app.operations import SystemEvent, WorkerHeartbeat
from app.profile import CandidateRecord

assert Account.metadata is Installation.metadata is Base.metadata
assert CandidateRecord.metadata is Base.metadata
assert Document.metadata is Base.metadata
assert FollowUp.metadata is Base.metadata
assert all(
    model.metadata is Base.metadata for model in (SystemEvent, TelegramDelivery, WorkerHeartbeat)
)
assert all(model.metadata is Base.metadata for model in (LoginWindow, OwnerSession))
assert all(model.metadata is Base.metadata for model in (AlertImport, InboxMessage))
assert all(model.metadata is Base.metadata for model in (GmailConnection, OAuthState))
assert all(
    model.metadata is Base.metadata
    for model in (Application, ApplicationControl, ApplicationEvent, DispatchUsage)
)
assert FeedCursor.metadata is Lead.metadata is Base.metadata
assert Posting.metadata is Base.metadata
assert PostingReview.metadata is Base.metadata
assert CompanySource.metadata is Base.metadata
assert job_table.metadata is Base.metadata
assert all(model.metadata is Base.metadata for model in (AICache, AIClaim, AIHealth, AIUsage))

if context.is_offline_mode():
    context.configure(dialect_name="postgresql", target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
else:
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
