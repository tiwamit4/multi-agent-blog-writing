"""Route operational events to the current job, including parallel graph tasks."""

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar

from langgraph.config import get_config

job_sink = ContextVar("blog_job_trace_sink", default=None)

def step_name(node):
    names = {"router": "Choose research strategy", "orchestrator": "Plan outline",
             "worker": "Write section", "research": "Gather evidence",
             "trend_scout": "Find trending sources", "gap_analyst": "Suggest topics",
             "ranker": "Rank topics", "reducer": "Assemble article"}
    return names.get(node, str(node).replace("_", " ").capitalize())


def model_task(schema):
    return {"RouterDecision": "choose whether to search the web", "Plan": "draft the outline",
            "EvidencePack": "select relevant sources", "DiscoveryIdeaSet": "suggest topic ideas",
            "GlobalImagePlan": "plan article illustrations"}.get(schema.__name__, schema.__name__)


def event(message, level=logging.INFO):
    try:
        node = get_config().get("metadata", {}).get("langgraph_node", "workflow")
    except RuntimeError:
        node = "workflow"
    message = f"[{step_name(node)}] {message}"
    sink = job_sink.get()
    if sink is not None:
        sink(message, level=level)
    else:
        logging.getLogger(__name__).log(level, message)


@contextmanager
def operation(label):
    start = time.perf_counter()
    event(f"Started: {label}.")
    try:
        yield
    except Exception as error:
        event(f"Failed after {time.perf_counter()-start:.2f}s: {label} ({type(error).__name__}).", logging.WARNING)
        raise
    else:
        event(f"Finished in {time.perf_counter()-start:.2f}s: {label}.")
