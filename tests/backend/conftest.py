from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from blog_writer.models import Plan, Task


def pytest_configure(config: pytest.Config) -> None:
    """Isolate test run history and credentials before collecting test modules."""
    resources = ExitStack()
    config.add_cleanup(resources.close)
    database_dir = resources.enter_context(TemporaryDirectory(prefix="blog-writer-tests-", ignore_cleanup_errors=True))
    env = resources.enter_context(pytest.MonkeyPatch.context())
    env.setenv("BLOG_WRITER_DB_PATH", str(Path(database_dir) / "runs.sqlite3"))
    env.setenv("LANGSMITH_TRACING", "false")
    env.setenv("LANGCHAIN_TRACING_V2", "false")
    for key in ("GROQ_API_KEY", "TAVILY_API_KEY", "GOOGLE_API_KEY"):
        env.setenv(key, "offline-test-key")


@pytest.fixture
def sample_plan() -> Plan:
    return Plan(
        blog_title="Reliable Agents",
        audience="Python developers",
        tone="Clear and practical",
        blog_kind="tutorial",
        constraints=["Use concrete examples"],
        tasks=[
            Task(
                id=index,
                title=f"Section {index}",
                goal=f"Explain concept {index}",
                bullets=["Motivation", "Implementation", "Verification"],
                target_words=200,
                tags=[f"topic-{index}"],
                requires_research=index == 2,
                requires_citations=index == 2,
            )
            for index in range(1, 6)
        ],
    )


@pytest.fixture
def sample_state(sample_plan: Plan) -> dict:
    return {
        "topic": "Reliable AI agents",
        "blog_id": "test-blog-123",
        "mode": "hybrid",
        "needs_research": True,
        "queries": ["reliable AI agents"],
        "max_results_per_query": 5,
        "research_errors": [],
        "evidence": [],
        "plan": sample_plan,
        "as_of": "2026-06-22",
        "recency_days": 45,
        "sections": [],
        "target_task_id": None,
        "merged_md": "",
        "md_with_placeholders": "",
        "image_specs": [],
        "artifact_path": "",
        "final": "",
    }
