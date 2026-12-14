"""HTTP workflow checks with isolated persistence and offline graph execution."""

from unittest.mock import Mock

from fastapi.testclient import TestClient

from api import main
from blog_writer.graph import build_section_draft_regeneration_graph
from blog_writer.persistence import RunStore


def test_two_blank_sections_can_be_regenerated_one_at_a_time(tmp_path, monkeypatch, sample_state):
    store = RunStore(tmp_path / "registry.sqlite3")
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "ACTIVE_JOBS", {})
    monkeypatch.setattr(main, "section_draft_regeneration_app", build_section_draft_regeneration_graph(None))
    monkeypatch.setattr("blog_writer.writing.invoke_text", lambda *_: "## Recovered section")

    def persist(run_id, phase, state):
        store.create_run(run_id=run_id, checkpoint_thread_id=run_id, phase=phase, state=state)
        store.update_run(run_id=run_id, status="completed", state=state, metrics={},
                         node_counts={}, logs=[], elapsed_seconds=0, error=None)

    def complete(graph, state, phase):
        run_id = f"regenerated-{state['target_task_id']}"
        persist(run_id, phase, graph.invoke(state))
        return {"run_id": run_id, "status": "completed", "phase": phase}

    monkeypatch.setattr(main, "_start_phase", complete)
    persist("writing", "writing", sample_state)
    client = TestClient(main.app)
    drafts = [{"task_id": t.id, "markdown": "" if t.id <= 2 else f"  Human edit {t.id}\n\n"}
              for t in sample_state["plan"].tasks]
    approval = client.post("/runs/writing/approve-sections", json={"sections": drafts})
    assert approval.status_code == 422
    assert approval.json()["detail"] == "Section 1 is blank. Section 2 is blank."

    run_id = "writing"
    for task_id in (1, 2):
        response = client.post(f"/runs/{run_id}/regenerate-section",
                               json={"target_task_id": task_id, "sections": drafts})
        assert response.status_code == 200, response.text
        run_id = response.json()["run_id"]
        drafts[task_id - 1]["markdown"] = "## Recovered section"
        expected = [[row["task_id"], row["markdown"]] for row in drafts]
        assert client.get(f"/runs/{run_id}").json()["current_state"]["sections"] == expected


def test_live_section_checks_match_approval_without_starting_or_saving(tmp_path, monkeypatch, sample_state):
    store = RunStore(tmp_path / "check-sections.sqlite3")
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "ACTIVE_JOBS", {})
    start = Mock()
    monkeypatch.setattr(main, "_start_phase", start)
    url = "https://example.org/report"
    source = {"title": "Report", "url": url}
    state = {**sample_state, "evidence": [source]}
    tasks = state["plan"].tasks
    for task in tasks[:3]:
        task.requires_citations = True
    store.create_run(run_id="review", checkpoint_thread_id="review", phase="writing", state=state)
    store.update_run(run_id="review", status="completed", state=state, metrics={}, node_counts={},
                     logs=[], elapsed_seconds=0, error=None)
    client = TestClient(main.app)
    drafts = [{"task_id": task.id, "markdown": f"Draft for section {task.id}"} for task in tasks]
    drafts[1]["markdown"] += f" `[Source]({url})`"
    drafts[2]["markdown"] += f" [Source]({url})"
    drafts[3]["markdown"] = "## Heading without a body"
    response = client.post("/runs/review/check-sections", json={"sections": drafts})
    assert response.status_code == 200
    checks = response.json()
    assert [item["linked_source_indexes"] for item in checks[:3]] == [[], [], [0]]
    assert all(item["has_body"] and item["requires_citations"] for item in checks[:3])
    assert not checks[3]["has_body"]
    blocked = client.post("/runs/review/approve-sections", json={"sections": drafts})
    assert blocked.status_code == 422
    assert blocked.json()["detail"].count("needs an approved citation") == 2

    drafts[0]["markdown"] += f" [Source]({url})"
    updated = client.post("/runs/review/check-sections", json={"sections": drafts}).json()
    assert updated[0]["linked_source_indexes"] == [0]
    assert updated[1:] == checks[1:]
    assert store.get_run("review")["state"]["sections"] == []
    start.assert_not_called()


def test_review_lifecycle_over_http(tmp_path, monkeypatch, sample_plan):
    store = RunStore(tmp_path / "registry.sqlite3")
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "ACTIVE_JOBS", {})
    monkeypatch.setattr(main, "RUNS_ROOT", tmp_path / "runs")
    monkeypatch.setattr(main, "IMAGES_ROOT", tmp_path / "images")

    def complete(graph, state, phase):
        store.create_run(run_id=phase, checkpoint_thread_id=phase, phase=phase, state=state)
        store.update_run(run_id=phase, status="completed", state=state, metrics={},
                         node_counts={}, logs=[], elapsed_seconds=1, error=None)
        return {"run_id": phase, "phase": phase, "status": "completed"}

    monkeypatch.setattr(main, "_start_phase", complete)
    client = TestClient(main.app)
    assert client.get("/health").json() == {"status": "ok"}
    url = "https://example.org/source"
    sections = [{"task_id": t.id, "markdown": f"{t.title} [Source]({url})"} for t in sample_plan.tasks]
    steps = [
        ("/runs/evidence", {"topic": "Test topic"}, "evidence"),
        ("/runs/evidence/approve-sources", {"evidence": [{"title": "Source", "url": url}]}, "planning"),
        ("/runs/planning/approve-outline", {"plan": sample_plan.model_dump()}, "writing"),
        ("/runs/writing/regenerate-section", {"target_task_id": 1, "sections": sections}, "section_regeneration"),
        ("/runs/section_regeneration/approve-sections", {"sections": sections}, "finalizing"),
    ]
    for path, payload, phase in steps:
        response = client.post(path, json=payload)
        assert response.status_code == 200, response.text
        assert response.json()["phase"] == phase
        assert client.get(f"/runs/{phase}").json()["status"] == "completed"
    assert len(client.get("/runs").json()) == len(steps)
    progress = client.get("/runs/evidence/progress").json()
    assert progress["status"] == "completed"
    assert "current_state" not in progress
    assert client.get("/runs/missing/progress").status_code == 404
    for markdown in ("##", f"## Title\n\n[Source]({url})"):
        edited = [dict(s, markdown=markdown) if s["task_id"] == 2 else s for s in sections]
        response = client.post("/runs/writing/approve-sections", json={"sections": edited})
        assert response.status_code == 422
        assert "needs draft text" in response.json()["detail"]
        assert ("needs an approved citation" in response.json()["detail"]) == (markdown == "##")
    assert len(client.get("/runs").json()) == len(steps)
    for markdown in ["No citation", f"`[Source]({url})`", f"![image]({url})", "[Other](https://other.example)"]:
        edited = [dict(s, markdown=markdown) if s["task_id"] == 2 else s for s in sections]
        rejected = client.post("/runs/writing/approve-sections", json={"sections": edited})
        assert rejected.status_code == 422
        assert "Section 2" in rejected.json()["detail"]
    for invalid in ([], sections[:-1], sections + sections[:1],
                    sections + [{"task_id": 999, "markdown": "Unknown"}],
                    [dict(sections[0], markdown="   "), *sections[1:]]):
        assert client.post("/runs/writing/approve-sections", json={"sections": invalid}).status_code == 422
    assert client.post("/runs/writing/regenerate-section", json={"target_task_id": 999}).status_code == 422
    for invalid in ([], sections[:-1], sections + sections[:1],
                    sections + [{"task_id": 999, "markdown": "Unknown"}],
                    [dict(sections[0], markdown="   "), *sections[1:]]):
        assert client.post("/runs/writing/approve-sections", json={"sections": invalid}).status_code == 422
    assert client.post("/runs/writing/regenerate-section", json={"target_task_id": 999}).status_code == 422
    for action, payload in [
        ("approve-sources", {"evidence": []}),
        ("approve-outline", {"plan": sample_plan.model_dump()}),
        ("approve-sections", {"sections": sections}),
        ("regenerate-section", {"target_task_id": 1}),
    ]:
        assert client.post(f"/runs/finalizing/{action}", json=payload).status_code == 409
    assert client.post("/runs/evidence/approve-outline", json={"plan": sample_plan.model_dump()}).status_code == 409
    for action, payload in [
        ("approve-sources", {"evidence": []}),
        ("approve-outline", {"plan": sample_plan.model_dump()}),
        ("approve-sections", {"sections": sections}),
        ("regenerate-section", {"target_task_id": 1}),
    ]:
        assert client.post(f"/runs/finalizing/{action}", json=payload).status_code == 409
    assert client.post("/runs/evidence/approve-outline", json={"plan": sample_plan.model_dump()}).status_code == 409
    assert client.delete("/runs/finalizing/blog").json()["deleted_runs"] == len(steps)
    assert client.get("/runs").json() == []

    job = Mock()
    job.snapshot.return_value = {"id": "active", "phase": "writing", "status": "cancelling"}
    main.ACTIVE_JOBS["active"] = job
    assert client.post("/runs/active/cancel").json()["status"] == "cancelling"
    job.cancel.assert_called_once()
