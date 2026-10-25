"""Alembic migration environment for splent_feature_confirmemail.

The feature has no model: its links are auth's one-time tokens, and the
empty table it was scaffolded with goes in confirmemail0002_drop_scaffold.
"""

from splent_framework.migrations.feature_env import run_feature_migrations

FEATURE_NAME = "splent_feature_confirmemail"
FEATURE_TABLES = set()

run_feature_migrations(FEATURE_NAME, FEATURE_TABLES)
