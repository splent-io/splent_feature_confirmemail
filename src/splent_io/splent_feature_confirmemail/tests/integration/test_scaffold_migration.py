"""confirmemail0002_drop_scaffold against the test database, up and down:
the empty table the feature was scaffolded with goes (ID-18)."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from splent_framework.db import db
from splent_framework.fixtures.fixtures import _reset_db

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"


def _load(filename):
    spec = importlib.util.spec_from_file_location(
        f"{filename[:-3]}_under_test", VERSIONS / filename
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load("confirmemail0002_drop_scaffold.py")


def _run(step):
    db.session.remove()
    with db.engine.connect() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            getattr(MIGRATION, step)()
        connection.commit()


def _has_table() -> bool:
    return sa.inspect(db.engine).has_table(MIGRATION.TABLE)


def test_the_empty_table_goes_and_a_downgrade_brings_it_back(test_app):
    assert len(MIGRATION.revision) <= 32
    assert MIGRATION.down_revision == "126da35a357f"
    with test_app.app_context():
        _reset_db()
        try:
            _run("downgrade")
            assert _has_table()

            _run("upgrade")
            assert not _has_table()
        finally:
            _reset_db()


def test_an_upgrade_where_the_table_is_gone_already_does_nothing(test_app):
    with test_app.app_context():
        _reset_db()
        assert not _has_table()

        _run("upgrade")

        assert not _has_table()


def test_the_feature_declares_no_model():
    from splent_framework.db import db as shared

    assert MIGRATION.TABLE not in shared.metadata.tables
