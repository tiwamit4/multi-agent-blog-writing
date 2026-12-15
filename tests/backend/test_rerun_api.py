"""Offline API checks for repeating a failed or partially successful stage."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from api import main
from blog_writer.models import EvidenceItem, Plan
from blog_writer.persistence import RunStore
from blog_writer.workflow import discovery_state


class EchoGraph:
    def stream(self, inputs, *, config, stream_mode):
        self.inputs = deepcopy(inputs)
        yield "values", inputs


@pytest.fixture
def registry(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "registry.sqlite3")
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "ACTIVE_JOBS", {})
    return store


def persist(store, run_id, phase, status, state):
    store.create_run(run_id=run_id, checkpoint_thread_id=run_id, phase=phase, state=state)
    store.update_run(run_id=run_id, status=status, state=state, metrics={}, node_counts={},
                     logs=["Original attempt"], elapsed_seconds=1, error="Timed out" if status == "failed" else None)


@pytest.mark.parametrize(("phase", "graph_name"), [
    ("evidence", "evidence_app"), ("planning", "planning_app"), ("writing", "writing_app"),
    ("section_regeneration", "section_draft_regeneration_app"), ("finalizing", "finalizing_app"),
    ("discovery", "discovery_app"),
])
def test_failed_stage_can_be_rerun_with_saved_inputs(registry, monkeypatch, sample_state, phase, graph_name):
    graph = EchoGraph()
    monkeypatch.setattr(main, graph_name, graph)
    state = {
        **sample_state, "topic": "India US trade deal", "blog_id": "same-blog", "as_of": "2026-12-15",
        "requested_recency_days": 14, "research_mode": "always", "queries": ["partial search"],
        "evidence": [EvidenceItem(title="Approved source", url="https://example.org/source")],
        "sections": [(1, "Human-edited draft")], "target_task_id": 1, "final": "Partial article",
    }
    if phase == "discovery":
        state = discovery_state("trade policy", "2026-12-15", 14, 6)
        state["discovery_queries"] = ["previous search"]
    persist(registry, "old", phase, "failed", state)
    with TestClient(main.app) as client:
        assert client.get("/runs/old").json()["rerun_reason"]
        response = client.post("/runs/old/rerun")
        assert response.status_code == 200, response.text
        assert response.json()["phase"] == phase
        new_id = response.json()["run_id"]
        assert new_id != "old"
        main.ACTIVE_JOBS[new_id]._thread.join(timeout=5)
        assert client.get(f"/runs/{new_id}").json()["status"] == "completed"
        assert client.get("/runs/old").json()["error"] == "Timed out"
    if phase == "discovery":
        assert graph.inputs["seed_topic"] == "trade policy"
        assert graph.inputs["discovery_queries"] == []
        assert graph.inputs["max_ideas"] == 6
        return
    assert graph.inputs["blog_id"] == "same-blog"
    assert graph.inputs["topic"] == "India US trade deal"
    assert graph.inputs["as_of"] == "2026-12-15"
    assert graph.inputs["final"] == ""
    if phase == "evidence":
        assert graph.inputs["queries"] == graph.inputs["evidence"] == []
        assert graph.inputs["research_mode"] == "always"
        assert graph.inputs["recency_days"] == 14
    else:
        assert graph.inputs["evidence"][0].title == "Approved source"
    if phase in {"writing", "section_regeneration", "finalizing"}:
        assert isinstance(graph.inputs["plan"], Plan)
    if phase in {"evidence", "planning", "writing"}:
        assert graph.inputs["sections"] == []
    else:
        assert graph.inputs["sections"] == [(1, "Human-edited draft")]
    if phase == "section_regeneration":
        assert graph.inputs["target_task_id"] == 1
    if phase == "finalizing":
        assert graph.inputs["article_version_id"] == new_id


def test_rerun_guards_and_partial_failure_notices(registry, monkeypatch, sample_state):
    monkeypatch.setattr(main, "evidence_app", EchoGraph())
    state = {**sample_state, "blog_id": "shared", "as_of": "2026-12-15"}
    persist(registry, "partial", "evidence", "completed", {**state, "research_errors": ["Search timed out"]})
    persist(registry, "active", "planning", "running", state)
    persist(registry, "done", "writing", "completed", state)
    with TestClient(main.app) as client:
        assert "searches failed" in client.get("/runs/partial").json()["rerun_reason"]
        assert client.get("/runs/done").json()["rerun_reason"] is None
        assert client.post("/runs/missing/rerun").status_code == 404
        assert client.post("/runs/active/rerun").status_code == 409
        assert client.post("/runs/done/rerun").status_code == 409
        assert "active stage" in client.post("/runs/partial/rerun").json()["detail"]
        persist(registry, "image-warning", "finalizing", "completed", {**state, "image_errors": ["Image failed"]})
        assert "image generation" in client.get("/runs/image-warning").json()["rerun_reason"]
