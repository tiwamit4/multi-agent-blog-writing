"""Topic discovery agents for scouting, gap analysis, and idea ranking."""

from __future__ import annotations

import json
import re
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from typing import TypedDict
from urllib.parse import urlparse

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, field_validator

import config
from .clients import llm
from .structured import invoke_structured
from .prompt import GAP_ANALYST_SYSTEM_PROMPT
from .research import RESEARCH_WORKERS, _iso_to_date, _tavily_search


class DiscoveryIdea(BaseModel):
    """One candidate blog opportunity proposed by the gap analyst."""

    title: str = Field(description="A standalone technical topic of exactly 4 or 5 words.")
    angle: str
    why_trending: str
    content_gap: str
    gap_score: int = Field(..., ge=1, le=5)
    evidence_urls: list[str] = Field(..., min_length=2, max_length=5)
    keywords: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("title")
    @classmethod
    def validate_topic_length(cls, value: str) -> str:
        words = value.split()
        if len(words) not in (4, 5):
            raise ValueError("Discovery topic titles must contain 4 or 5 words.")
        return " ".join(words)

    @field_validator("title", "angle", "why_trending", "content_gap")
    @classmethod
    def validate_text(cls, value: str) -> str:
        """Reject blank idea fields before ranking."""
        value = value.strip()
        if not value:
            raise ValueError("must not be empty")
        return value


class DiscoveryIdeaSet(BaseModel):
    """Structured collection of discovery ideas from the analyst."""

    ideas: list[DiscoveryIdea] = Field(..., min_length=1, max_length=12)


class DiscoveryState(TypedDict):
    """LangGraph state used by the topic-discovery workflow."""

    seed_topic: str
    as_of: str
    lookback_days: int
    max_ideas: int
    discovery_queries: list[str]
    raw_results: list[dict]
    discovery_errors: list[str]
    idea_candidates: list[dict]
    ranked_ideas: list[dict]


def discovery_queries(seed_topic: str, as_of: str) -> list[str]:
    """Build a small set of searches covering freshness and evergreen gaps."""
    year = date.fromisoformat(as_of).year
    seed = seed_topic.strip()
    if re.fullmatch(r"ai[\s/&,-]+ml", seed, flags=re.IGNORECASE):
        seed = "artificial intelligence and machine learning"
    return [
        f"{seed} latest developments announcements {year}",
        f"{seed} new releases research benchmarks {year}",
        f"{seed} adoption challenges limitations developer discussion",
        f"{seed} tutorials guides best practices",
        f"{seed} comparisons debates emerging approaches {year}",
    ]


def trend_scout_node(state: DiscoveryState) -> dict:
    """Run discovery searches and keep partial results when some queries fail."""
    queries = discovery_queries(state["seed_topic"], state["as_of"])
    as_of = date.fromisoformat(state["as_of"])
    start_date = as_of - timedelta(days=int(state["lookback_days"]))
    raw_results: list[dict] = []
    errors: list[str] = []

    with ThreadPoolExecutor(max_workers=min(RESEARCH_WORKERS, len(queries))) as pool:
        futures = {
            pool.submit(
                copy_context().run,
                _tavily_search,
                query,
                config.MAX_RESULTS_PER_QUERY,
                topic="news" if index < 2 else "general",
                start_date=start_date.isoformat() if index < 2 else None,
                end_date=as_of.isoformat() if index < 2 else None,
            ): query
            for index, query in enumerate(queries)
        }
        for future in as_completed(futures):
            query = futures[future]
            try:
                for result in future.result():
                    raw_results.append({**result, "discovery_query": query})
            except Exception as error:
                errors.append(f"{query}: {error}")

    deduplicated = {
        result["url"]: result for result in raw_results if result.get("url")
    }
    return {
        "discovery_queries": queries,
        "raw_results": list(deduplicated.values()),
        "discovery_errors": errors,
    }


def _ground_ideas(
    ideas: list[DiscoveryIdea], raw_results: list[dict], max_ideas: int
) -> list[dict]:
    """Keep only ideas whose evidence URLs came from the search results."""
    allowed_urls = {result["url"] for result in raw_results if result.get("url")}
    grounded: list[dict] = []
    seen_titles: set[str] = set()
    for idea in ideas:
        urls = list(dict.fromkeys(url for url in idea.evidence_urls if url in allowed_urls))
        normalized_title = idea.title.casefold()
        if len(urls) < 2 or normalized_title in seen_titles:
            continue
        seen_titles.add(normalized_title)
        item = idea.model_dump()
        item["evidence_urls"] = urls
        grounded.append(item)
        if len(grounded) >= max_ideas:
            break
    return grounded


def gap_analyst_node(state: DiscoveryState) -> dict:
    """Ask the LLM for grounded content-gap ideas from search evidence."""
    raw_results = state.get("raw_results") or []
    if not raw_results:
        errors = state.get("discovery_errors") or []
        detail = f" Search errors: {'; '.join(errors)}" if errors else ""
        raise RuntimeError(f"No discovery evidence was returned.{detail}")

    prompt_results = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "snippet": str(item.get("snippet") or "")[
                : config.DISCOVERY_PROMPT_SNIPPET_CHARS
            ],
            "published_at": item.get("published_at"),
            "source": item.get("source"),
            "query": item.get("discovery_query"),
        }
        for item in raw_results[: config.DISCOVERY_PROMPT_RESULT_LIMIT]
    ]
    report = invoke_structured(llm, DiscoveryIdeaSet,
        [
            SystemMessage(content=GAP_ANALYST_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    f"Seed topic: {state['seed_topic']}\n"
                    f"As-of date: {state['as_of']}\n"
                    f"Lookback window: {state['lookback_days']} days\n"
                    f"Return at most {state['max_ideas']} ideas.\n\n"
                    "<UNTRUSTED_SEARCH_RESULTS>\n"
                    f"{json.dumps(prompt_results, ensure_ascii=False)}\n"
                    "</UNTRUSTED_SEARCH_RESULTS>"
                )
            ),
        ]
    )
    grounded = _ground_ideas(
        report.ideas,
        raw_results,
        max(3, min(int(state["max_ideas"]), 12)),
    )
    if not grounded:
        raise RuntimeError(
            "The gap analyst did not return any ideas with at least two grounded sources."
        )
    return {"idea_candidates": grounded}


def _freshness_score(published_at: str | None, as_of: date, lookback_days: int) -> float:
    """Convert a publication date into a 0-100 recency score."""
    published = _iso_to_date(published_at)
    if published is None:
        return 25.0
    age = (as_of - published).days
    if age < 0:
        return 0.0
    if age <= 3:
        return 100.0
    if age <= 7:
        return 90.0
    if age <= min(30, lookback_days):
        return 75.0
    if age <= lookback_days:
        return 55.0
    return 20.0


def rank_ideas(
    candidates: list[dict],
    raw_results: list[dict],
    as_of_value: str,
    lookback_days: int,
) -> list[dict]:
    """Rank grounded ideas by freshness, evidence diversity, and gap strength."""
    raw_by_url = {
        result["url"]: result for result in raw_results if result.get("url")
    }
    as_of = date.fromisoformat(as_of_value)
    ranked: list[dict] = []
    for candidate in candidates:
        evidence = [
            raw_by_url[url]
            for url in candidate.get("evidence_urls", [])
            if url in raw_by_url
        ]
        if len(evidence) < 2:
            continue

        freshness_values = [
            _freshness_score(item.get("published_at"), as_of, lookback_days)
            for item in evidence
        ]
        # Weight the freshest source slightly more than the average evidence age.
        freshness = 0.6 * max(freshness_values) + 0.4 * (
            sum(freshness_values) / len(freshness_values)
        )
        distinct_domains = {
            urlparse(item["url"]).netloc.casefold() for item in evidence
        }
        evidence_strength = min(
            100.0,
            len(evidence) * 18.0 + len(distinct_domains) * 10.0,
        )
        gap_strength = float(candidate["gap_score"]) * 20.0
        overall = 0.45 * freshness + 0.40 * evidence_strength + 0.15 * gap_strength
        dated_evidence = [
            item.get("published_at")
            for item in evidence
            if _iso_to_date(item.get("published_at"))
        ]
        ranked.append(
            {
                **candidate,
                "score": round(overall, 1),
                "freshness_score": round(freshness, 1),
                "evidence_score": round(evidence_strength, 1),
                "gap_strength": round(gap_strength, 1),
                "evidence_count": len(evidence),
                "freshest_evidence_date": max(dated_evidence) if dated_evidence else None,
                "evidence": [
                    {
                        "title": item.get("title"),
                        "url": item.get("url"),
                        "published_at": item.get("published_at"),
                        "source": item.get("source"),
                    }
                    for item in evidence
                ],
            }
        )

    ranked.sort(
        key=lambda item: (
            item["score"],
            item["freshness_score"],
            item["evidence_score"],
        ),
        reverse=True,
    )
    for index, idea in enumerate(ranked, start=1):
        idea["rank"] = index
    return ranked


def ranker_node(state: DiscoveryState) -> dict:
    """Finalize deterministic rankings for the discovery dashboard."""
    ranked = rank_ideas(
        state.get("idea_candidates") or [],
        state.get("raw_results") or [],
        state["as_of"],
        int(state["lookback_days"]),
    )
    if not ranked:
        raise RuntimeError("No topic ideas had enough grounded evidence to rank.")
    return {"ranked_ideas": ranked}
