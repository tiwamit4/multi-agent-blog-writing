"""Shared state creation and approval transitions for the API."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import uuid4

import config
from .models import EvidenceItem, Plan


def initial_state(topic: str, as_of: date, recency_days: int | None = None, research_mode: str = "auto") -> dict[str, Any]:
    """Create a fresh graph state for a new blog run."""
    return {
        "topic": topic.strip(),
        "blog_id": uuid4().hex[:12],
        "mode": "",
        "needs_research": False,
        "queries": [],
        "max_results_per_query": config.DEFAULT_MAX_RESULTS_PER_QUERY,
        "research_errors": [],
        "evidence": [],
        "plan": None,
        "as_of": as_of.isoformat(),
        "recency_days": recency_days or 7,
        "requested_recency_days": recency_days,
        "research_mode": research_mode,
        "sections": [],
        "target_task_id": None,
        "merged_md": "",
        "md_with_placeholders": "",
        "image_specs": [],
        "artifact_path": "",
        "final": "",
    }


def reset_article_fields(state: dict[str, Any]) -> dict[str, Any]:
    """Clear generated article fields while preserving sections and task selection."""
    updated = dict(state)
    updated.pop("article_version_id", None)
    # Older runs stored image-planning warnings alongside research warnings.
    updated["research_errors"] = [warning for warning in state.get("research_errors", [])
                                  if not warning.startswith("Image planning skipped:")]
    updated.update({
        "merged_md": "",
        "md_with_placeholders": "",
        "image_specs": [],
        "image_errors": [],
        "artifact_path": "",
        "final": "",
    })
    return updated


def reset_downstream_fields(state: dict[str, Any]) -> dict[str, Any]:
    """Clear derived article fields and any previous regeneration selection."""
    updated = reset_article_fields(state)
    updated.pop("section_regeneration_warning", None)
    updated["target_task_id"] = None
    return updated


def state_with_evidence(
    state: dict[str, Any],
    evidence: list[EvidenceItem],
) -> dict[str, Any]:
    """Attach human-approved evidence and clear later workflow results."""
    updated = reset_downstream_fields(state)
    mode = state.get("mode") or "closed_book"
    if evidence and mode == "closed_book":
        mode = "hybrid"
    if not evidence:
        mode = "closed_book"
    updated.update(
        {
            "mode": mode,
            "needs_research": bool(evidence),
            "evidence": evidence,
            "plan": None,
            "sections": [],
        }
    )
    return updated


def state_with_plan(state: dict[str, Any], plan: Plan) -> dict[str, Any]:
    """Attach a human-approved outline and clear generated sections."""
    updated = reset_downstream_fields(state)
    updated.update({"plan": plan, "sections": []})
    return updated


def state_with_sections(
    state: dict[str, Any],
    sections: list[tuple[int, str]],
) -> dict[str, Any]:
    """Attach human-approved section markdown in deterministic task order."""
    updated = reset_downstream_fields(state)
    updated["sections"] = sorted(sections, key=lambda item: item[0])
    return updated


def discovery_state(seed_topic: str, as_of: str, lookback_days: int, max_ideas: int) -> dict[str, Any]:
    """Build the inputs for a new or repeated discovery search."""
    return {
        "seed_topic": seed_topic,
        "as_of": as_of,
        "lookback_days": lookback_days,
        "max_ideas": max_ideas,
        "discovery_queries": [],
        "raw_results": [],
        "discovery_errors": [],
        "idea_candidates": [],
        "ranked_ideas": [],
    }


def rerun_inputs(phase: str, state: dict[str, Any]) -> dict[str, Any]:
    """Rebuild phase inputs without carrying over its partial outputs."""
    if phase == "discovery":
        return discovery_state(state["seed_topic"], state["as_of"], state["lookback_days"], state["max_ideas"])
    if phase == "evidence":
        fresh = initial_state(
            state["topic"], date.fromisoformat(state["as_of"]),
            state.get("requested_recency_days"), state.get("research_mode", "auto"),
        )
        fresh["blog_id"] = state["blog_id"]
        fresh["max_results_per_query"] = state.get("max_results_per_query", config.DEFAULT_MAX_RESULTS_PER_QUERY)
        return fresh
    if phase == "planning":
        return {**reset_downstream_fields(state), "plan": None, "sections": []}
    if phase == "writing" and state.get("plan"):
        return state_with_plan(state, state["plan"])
    if phase == "section_regeneration" and state.get("plan") and state.get("target_task_id") is not None:
        return {**state_with_sections(state, state["sections"]), "target_task_id": state["target_task_id"]}
    if phase == "finalizing" and state.get("plan") and state.get("sections"):
        return state_with_sections(state, state["sections"])
    raise ValueError("The run does not have the inputs needed to repeat this stage.")
