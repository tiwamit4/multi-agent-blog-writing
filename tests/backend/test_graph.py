from __future__ import annotations

from langgraph.checkpoint.memory import InMemorySaver
from datetime import date
from unittest.mock import Mock

from blog_writer.graph import (
    build_discovery_graph,
    build_evidence_graph,
    build_finalizing_graph,
    build_planning_graph,
    build_section_draft_regeneration_graph,
    build_section_regeneration_graph,
    build_writing_graph,
)
from blog_writer.router import route_next
from blog_writer.models import RouterDecision
from blog_writer.workflow import initial_state


def test_route_next_uses_normalized_research_state() -> None:
    assert route_next({"needs_research": True}) == "research"
    assert route_next({"needs_research": False}) == "orchestrator"


def test_all_phase_graphs_compile_with_an_in_memory_checkpointer() -> None:
    checkpointer = InMemorySaver()
    assert build_discovery_graph(checkpointer)
    assert build_evidence_graph(checkpointer)
    assert build_finalizing_graph(checkpointer)
    assert build_planning_graph(checkpointer)
    assert build_section_draft_regeneration_graph(checkpointer)
    assert build_writing_graph(checkpointer)
    assert build_section_regeneration_graph(checkpointer)


def test_research_override_controls_graph_and_tavily_window(monkeypatch):
    route = Mock(return_value=RouterDecision(needs_research=False, mode="closed_book", reason="Evergreen"))
    search = Mock(return_value=[])
    monkeypatch.setattr("blog_writer.router.invoke_structured", route)
    monkeypatch.setattr("blog_writer.research._tavily_search", search)
    graph = build_evidence_graph(None)
    as_of = date(2026, 12, 10)
    result = graph.invoke(initial_state("Python dictionaries", as_of, research_mode="never"))
    assert result["needs_research"] is False
    route.assert_not_called()
    search.assert_not_called()

    result = graph.invoke(initial_state("Python dictionaries", as_of, 14, "always"))
    assert result["needs_research"] is True
    assert result["mode"] == "hybrid" and result["recency_days"] == 14
    search.assert_called_once_with("Python dictionaries", result["max_results_per_query"],
                                   topic="general", start_date="2026-11-26", end_date="2026-12-10")
