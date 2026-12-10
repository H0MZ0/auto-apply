from alembic import context

from app.db import Base, get_engine, job_table
from app.discovery.models import CompanySource, Posting
from app.profile import CandidateRecord

assert CandidateRecord.metadata is Base.metadata
assert Posting.metadata is Base.metadata
assert CompanySource.metadata is Base.metadata
assert job_table.metadata is Base.metadata

if context.is_offline_mode():
    context.configure(dialect_name="postgresql", target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
else:
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
