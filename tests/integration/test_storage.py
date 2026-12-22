from pathlib import Path

import pytest
from alembic import command
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models import DocType
from app.services.memory import MemoryService
from app.utils.markdown import split_sections
from tests.conftest import ROOT, alembic_config
from tests.integration.helpers import on, text

SAMPLE = ROOT / ".project" / "memory-bank"


@pytest.fixture(params=sorted(SAMPLE.rglob("*.md")), ids=lambda path: path.name)
def sample(request: pytest.FixtureRequest) -> str:
    path: Path = request.param
    return path.read_text(encoding="utf-8")


async def test_sample_memory_survives_a_round_trip(memory: MemoryService, sample: str) -> None:
    await memory.replace_document(on("dev"), DocType.HISTORY, sample, author="minh")

    stored = await text(memory, "dev", DocType.HISTORY)

    def content(markdown: str) -> list[str]:
        return [line for line in markdown.split("\n") if line.strip()]

    assert content(stored) == content(sample)
    assert split_sections(stored) == split_sections(sample)


async def test_migrations_match_the_models(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.run_sync(lambda sync: command.check(alembic_config(sync)))
