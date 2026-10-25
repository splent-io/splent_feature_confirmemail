"""The empty confirmemail table goes.

The feature was scaffolded with a model of nothing but an id, which no code
wrote or read: the links it mails are auth's one-time tokens (auth_token)
since confirmemail 2.0. The model goes with this migration, and the table
with it. A downgrade brings the empty table back, as the first migration
made it.

Revision ID: confirmemail0002_drop_scaffold
Revises: 126da35a357f
"""

import sqlalchemy as sa
from alembic import op

revision = "confirmemail0002_drop_scaffold"
down_revision = "126da35a357f"
branch_labels = None
depends_on = None

TABLE = "confirmemail"


def upgrade():
    if sa.inspect(op.get_bind()).has_table(TABLE):
        op.drop_table(TABLE)


def downgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
