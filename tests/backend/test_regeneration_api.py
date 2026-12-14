"""Empty draft recovery through the API and section regeneration graph."""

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
