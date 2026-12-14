from fastapi.testclient import TestClient

from api import main
from blog_writer.persistence import RunStore


def test_delete_discovery_is_scoped_to_one_finished_run(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "runs.sqlite3")
    monkeypatch.setattr(main, "run_store", store)
    monkeypatch.setattr(main, "ACTIVE_JOBS", {})
    client = TestClient(main.app)
    for key, phase in [("a", "discovery"), ("b", "discovery"), ("c", "writing")]:
        store.create_run(run_id=key, checkpoint_thread_id=key, phase=phase, state={})
    with store._connect() as db:
        db.execute("CREATE TABLE checkpoints (thread_id TEXT)")
        db.executemany("INSERT INTO checkpoints VALUES (?)", [("a",), ("b",), ("c",)])
    assert client.delete("/runs/a/discovery").status_code == 409
    assert client.delete("/runs/c/discovery").status_code == 404
    store.update_run(run_id="a", status="completed", state={}, metrics={}, node_counts={}, logs=[], elapsed_seconds=1, error=None)
    assert client.delete("/runs/a/discovery").json() == {"deleted_runs": 1}
    assert client.get("/runs/a").status_code == 404
    assert client.get("/runs/b").status_code == client.get("/runs/c").status_code == 200
    with store._connect() as db:
        assert {r[0] for r in db.execute("SELECT thread_id FROM checkpoints")} == {"b", "c"}


def test_discovery_api_starts_shared_graph_with_validated_inputs(monkeypatch):
    captured = {}

    def start(graph, state, phase):
        captured.update(graph=graph, state=state, phase=phase)
        return {"run_id": "test-discovery", "phase": phase, "status": "running"}

    monkeypatch.setattr(main, "_start_phase", start)
    client = TestClient(main.app)
    response = client.post("/runs/discovery", json={
        "seed_topic": "  AI agents  ", "as_of": "2026-10-12",
        "lookback_days": 14, "max_ideas": 5,
    })
    assert response.status_code == 200
    assert captured["graph"] is main.discovery_app
    assert captured["phase"] == "discovery"
    assert captured["state"]["seed_topic"] == "AI agents"
    assert captured["state"]["as_of"] == "2026-10-12"
    assert captured["state"]["lookback_days"] == 14
    assert captured["state"]["max_ideas"] == 5
    assert captured["state"]["ranked_ideas"] == []


def test_discovery_api_rejects_invalid_inputs_before_starting(monkeypatch):
    def unexpected(*args):
        raise AssertionError("Invalid input must not start external work")

    monkeypatch.setattr(main, "_start_phase", unexpected)
    client = TestClient(main.app)
    for payload in [
        {"seed_topic": " "}, {"seed_topic": "AI", "lookback_days": 0},
        {"seed_topic": "AI", "max_ideas": 13}, {"seed_topic": "AI", "as_of": "invalid"},
    ]:
        assert client.post("/runs/discovery", json=payload).status_code == 422
