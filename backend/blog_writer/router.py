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
    decision = invoke_structured(llm, RouterDecision,
        [
            SystemMessage(content=ROUTER_SYSTEM_PROMPT),
            HumanMessage(content=f"Topic: {state['topic']}\nAs-of date: {state['as_of']}"),
        ]
    )

    if decision.mode == "open_book":
        recency_days = 7
    elif decision.mode == "hybrid":
        recency_days = 45
    else:
        recency_days = 3650

    queries = decision.queries[: config.ROUTER_QUERY_MAX]
    max_results = max(
        1,
        min(decision.max_results_per_query, config.MAX_RESULTS_PER_QUERY),
    )

    if decision.needs_research:
        event(f"Selected web research. Search the past {recency_days} days ({decision.mode.replace('_', ' ')} mode).")
    else:
        event("Skipped web search. The topic can be covered without fresh sources.")
    return {
        "needs_research": decision.needs_research,
        "mode": decision.mode,
        "queries": queries,
        "max_results_per_query": max_results,
        "recency_days": recency_days,
    }


def route_next(state: State) -> str:
    """Choose the next graph node based on the router's normalized decision."""
    return "research" if state["needs_research"] else "orchestrator"
