"""Research-routing node that decides whether a topic needs fresh evidence."""

from langchain_core.messages import HumanMessage, SystemMessage

import config
from .clients import llm
from .structured import invoke_structured
from .trace import event
from .models import RouterDecision, State
from .prompt import ROUTER_SYSTEM_PROMPT


def router_node(state: State) -> dict:
    """Classify the topic and produce bounded search settings for research."""
    if state.get("research_mode") == "never":
        event("Skipped web search at the writer's request.")
        return {"needs_research": False, "mode": "closed_book", "queries": []}

    decision = invoke_structured(llm, RouterDecision,
        [
            SystemMessage(content=ROUTER_SYSTEM_PROMPT),
            HumanMessage(content=f"Topic: {state['topic']}\nAs-of date: {state['as_of']}"),
        ]
    )

    forced = state.get("research_mode") == "always"
    mode = "hybrid" if forced and decision.mode == "closed_book" else decision.mode
    recency_days = state.get("requested_recency_days") or {"open_book": 7, "hybrid": 45, "closed_book": 3650}[mode]
    needs_research = forced or decision.needs_research
    queries = decision.queries[: config.ROUTER_QUERY_MAX] or ([state["topic"]] if needs_research else [])
    max_results = max(
        1,
        min(decision.max_results_per_query, config.MAX_RESULTS_PER_QUERY),
    )

    if needs_research:
        event(f"Web research {'requested by the writer' if forced else 'selected by the router'}: past {recency_days} days ({mode.replace('_', ' ')} mode).")
    else:
        event("Skipped web search. The topic can be covered without fresh sources.")
    return {
        "needs_research": needs_research,
        "mode": mode,
        "queries": queries,
        "max_results_per_query": max_results,
        "recency_days": recency_days,
    }


def route_next(state: State) -> str:
    """Choose the next graph node based on the router's normalized decision."""
    return "research" if state["needs_research"] else "orchestrator"
