from __future__ import annotations

import threading
import time
from blog_writer.jobs import GraphJob
class MemoryRunStore:
    def __init__(self) -> None:
        self.records = []

    def create_run(self, **record) -> None:
        self.records.append({"operation": "create", **record})

    def update_run(self, **record) -> None:
        self.records.append({"operation": "update", **record})


class BlockingGraph:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def stream(self, inputs, *, config, stream_mode):
        self.started.set()
        self.release.wait(timeout=2)
        yield "values", inputs


def test_graph_job_cancellation_is_persisted(sample_state) -> None:
    graph = BlockingGraph()
    store = MemoryRunStore()
    job = GraphJob(graph, sample_state, "planning", store=store).start()
    assert graph.started.wait(timeout=1)

    job.cancel()
    graph.release.set()
    deadline = time.time() + 2
    while job.snapshot()["status"] not in {"cancelled", "failed"} and time.time() < deadline:
        time.sleep(0.01)

    assert job.snapshot()["status"] == "cancelled"
    assert store.records[-1]["status"] == "cancelled"
