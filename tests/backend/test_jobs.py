from __future__ import annotations

import threading
import time
from blog_writer.jobs import GraphJob
from blog_writer.trace import event
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from langgraph.graph import StateGraph, START, END
from typing import TypedDict


class TraceState(TypedDict):
    topic: str


def test_graph_and_parallel_events_are_persisted_without_raw_state():
    def scout(state):
        with ThreadPoolExecutor() as pool:
            pool.submit(copy_context().run, event, "test web search").result()
        return {"topic": state["topic"]}

    builder = StateGraph(TraceState)
    builder.add_node("scout", scout)
    builder.add_edge(START, "scout")
    builder.add_edge("scout", END)
    store = MemoryRunStore()
    job = GraphJob(builder.compile(), {"topic": "private raw input"}, "discovery", store=store).start()
    job._thread.join(timeout=5)
    assert job.snapshot()["status"] == "completed"
    logs = "\n".join(store.records[-1]["logs"])
    assert "[Scout] test web search" in logs
    assert "[Scout] Step started." in logs and "[Scout] Step finished." in logs
    assert "private raw input" not in logs
    progress = job.progress(1)
    assert "current_state" not in progress
    assert progress["logs"] == job.snapshot()["logs"][1:]
    assert job.progress(10_000)["log_offset"] == 0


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
