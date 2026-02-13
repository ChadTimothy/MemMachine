"""Fixtures for integration tests."""
import os
import shutil
import subprocess

import pytest
import pytest_asyncio
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(".env.test"))

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer


def is_docker_available() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        result = subprocess.run(["docker", "info"], capture_output=True, timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return result.returncode == 0


@pytest.fixture(scope="session")
def pg_container():
    if os.environ.get("POSTGRES_HOST"):
        yield None
        return
    if not is_docker_available():
        pytest.skip("Docker is not available")
    with PostgresContainer("pgvector/pgvector:postgres-16") as container:
        yield container


@pytest_asyncio.fixture(scope="session")
async def pg_server(pg_container):
    if os.environ.get("POSTGRES_HOST"):
        yield {
            "host": os.environ.get("POSTGRES_HOST"),
            "port": int(os.environ.get("POSTGRES_PORT", 5432)),
            "user": os.environ.get("POSTGRES_USER"),
            "password": os.environ.get("POSTGRES_PASSWORD"),
            "database": os.environ.get("POSTGRES_DB"),
        }
        return

    host = pg_container.get_container_host_ip()
    port = int(pg_container.get_exposed_port(5432))
    yield {
        "host": host,
        "port": port,
        "user": pg_container.username,
        "password": pg_container.password,
        "database": pg_container.dbname,
    }


@pytest_asyncio.fixture
async def sqlalchemy_pg_engine(pg_server):
    engine = create_async_engine(
        URL.create(
            "postgresql+asyncpg",
            username=pg_server["user"],
            password=pg_server["password"],
            host=pg_server["host"],
            port=pg_server["port"],
            database=pg_server["database"],
        ),
    )
    # Create tables from peer architecture models
    from memmachine.common.postgresql.models import Base as CoreBase
    from memmachine.session.session_manager import Base as StmBase
    from memmachine.common.episode_store.episode_sqlalchemy_store import BaseEpisodeStore
    from memmachine.semantic_memory.storage.sqlalchemy_pgvector_semantic import BaseSemanticStorage

    async with engine.begin() as conn:
        await conn.run_sync(CoreBase.metadata.create_all)
        await conn.run_sync(StmBase.metadata.create_all)
        await conn.run_sync(BaseEpisodeStore.metadata.create_all)
        await conn.run_sync(BaseSemanticStorage.metadata.create_all)

    yield engine

    # Drop tables after test using CASCADE to handle cross-module FKs
    async with engine.begin() as conn:
        await conn.execute(
            __import__("sqlalchemy").text(
                "DROP TABLE IF EXISTS session_stm, session_peers, api_keys, sessions, peers, workspaces CASCADE"
            )
        )

    await engine.dispose()


@pytest.fixture(scope="session")
def falkordb_container():
    if os.environ.get("FALKORDB_HOST"):
        yield None
        return
    if not is_docker_available():
        pytest.skip("Docker is not available")
    with DockerContainer("falkordb/falkordb:latest").with_exposed_ports(6379) as container:
        yield container


@pytest.fixture(scope="session")
def falkordb_config(falkordb_container):
    host = os.environ.get("FALKORDB_HOST")
    if host:
        return {
            "host": host,
            "port": int(os.environ.get("FALKORDB_PORT", 6379)),
            "password": os.environ.get("FALKORDB_PASSWORD", ""),
        }
    return {
        "host": falkordb_container.get_container_host_ip(),
        "port": int(falkordb_container.get_exposed_port(6379)),
        "password": "",
    }
