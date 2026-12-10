import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.schema import CreateSchema, DropSchema

from app.main import create_app
from app.providers.local import LocalProviders


def pytest_addoption(parser):
    parser.addoption(
        "--postgres",
        action="store_true",
        help="Use the disposable local PostgreSQL database in TEST_POSTGRES_URL",
    )


def pytest_configure(config):
    if not config.getoption("--postgres"):
        return
    try:
        url = make_url(os.environ.get("TEST_POSTGRES_URL", ""))
    except ArgumentError:
        raise pytest.UsageError("--postgres requires TEST_POSTGRES_URL") from None
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "127.0.0.1"
        or not url.database
        or url.query
    ):
        raise pytest.UsageError(
            "Use a disposable PostgreSQL database on 127.0.0.1 with "
            "postgresql+psycopg and no URL query parameters"
        )


@pytest.fixture
def client(tmp_path, pytestconfig):
    if not pytestconfig.getoption("--postgres"):
        app = create_app(f"sqlite:///{tmp_path / 'test.db'}", providers=LocalProviders(), isolated_test_tenants=True)
        with TestClient(app) as test_client:
            yield test_client
        return

    admin = create_engine(os.environ["TEST_POSTGRES_URL"], connect_args={"connect_timeout": 5})
    schema = f"test_{uuid4().hex}"
    try:
        with admin.begin() as connection:
            connection.execute(CreateSchema(schema))
        try:
            test_url = admin.url.update_query_dict(
                {"options": f"-csearch_path={schema}", "connect_timeout": "5"}
            )
            app = create_app(test_url, providers=LocalProviders(), isolated_test_tenants=True)
            with TestClient(app) as test_client:
                with app.state.db.engine.connect() as connection:
                    assert connection.execute(text("SELECT current_schema()")).scalar_one() == schema
                yield test_client
        finally:
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin.dispose()
