"""Index ledger entries by creation time for last-minute shop counts (catalogue bookings, #324).

The rows and the version 2 header are unchanged; accounting policy 3 only adds a job kind, two
scopes and the "booked" attempt status. A database that reached 0012 from this code already has
the index (0012 creates the entries table from the current model), so it is created only if missing.
"""
from alembic import op
from sqlalchemy import inspect

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

INDEX = 'ix_accounting_entries_created'


def _has_index(db):
    return INDEX in {i['name'] for i in inspect(db).get_indexes('accounting_entries')}


def upgrade():
    if not _has_index(op.get_bind()):
        op.create_index(INDEX, 'accounting_entries', ['created'])


def downgrade():
    if _has_index(op.get_bind()):
        op.drop_index(INDEX, table_name='accounting_entries')
