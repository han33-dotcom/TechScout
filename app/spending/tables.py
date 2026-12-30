"""The spending ledger's two tables and its database connection."""
from contextlib import contextmanager

from sqlalchemy import JSON, Column, Float, Index, Integer, MetaData, Table, Text, create_engine

metadata = MetaData(naming_convention={'pk': 'pk_%(table_name)s'})

accounting_state = Table(
    'accounting_state', metadata,
    Column('id', Integer, primary_key=True),
    Column('payload', JSON, nullable=False),
)

accounting_entries = Table(
    'accounting_entries', metadata,
    Column('section', Text, primary_key=True),
    Column('key', Text, primary_key=True),
    Column('payload', JSON, nullable=False),
    Column('job_id', Text), Column('status', Text), Column('source', Text),
    Column('created', Float), Column('expires', Float),
    Index('ix_accounting_entries_job', 'job_id'),
    Index('ix_accounting_entries_status_expires', 'status', 'expires'),
    Index('ix_accounting_entries_source_created', 'source', 'created'),
    # Last-minute shop counts look reads up by time across all shops (catalogue bookings, #324).
    Index('ix_accounting_entries_created', 'created'),
)


class Storage:
    def __init__(self, database_url):
        self.engine = create_engine(database_url, future=True)

    @contextmanager
    def transaction(self):
        with self.engine.begin() as connection:
            yield connection
