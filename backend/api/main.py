"""FastAPI entrypoint for serving the blog workflow to a React frontend."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path, PurePosixPath
from threading import Lock
from typing import Any
from uuid import uuid4
import mimetypes
import zipfile

from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from blog_writer.app_logging import configure_terminal_logging
from blog_writer.graph import (
    discovery_app,
    evidence_app,
    finalizing_app,
    planning_app,
    section_draft_regeneration_app,
    writing_app,
)
from blog_writer.jobs import GraphJob, TERMINAL_JOB_STATUSES
from blog_writer.persistence import run_store
from blog_writer.section_markdown import has_section_body, section_parser
from blog_writer.paths import IMAGES_ROOT, RUNS_ROOT, is_within, safe_slug
from blog_writer.blog_deletion import (
    BlogDeleteConflictError,
    BlogNotFoundError,
    delete_saved_blog as delete_blog_record,
)
from blog_writer.workflow import (
    discovery_state,
    initial_state,
    rerun_inputs,
    state_with_evidence as _state_with_evidence,
    state_with_plan as _state_with_plan,
    state_with_sections as _state_with_sections,
)

from .schemas import (
    EvidenceApprovalRequest,
    OutlineApprovalRequest,
    RegenerateSectionRequest,
    RunSnapshotResponse,
    RunProgressResponse,
    RunStartResponse,
    SectionsApprovalRequest,
    SectionReadiness,
    SectionDraft,
    StartEvidenceRequest,
    StartDiscoveryRequest,
)


app = FastAPI(title="Multi-Agent Blog Writer API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

configure_terminal_logging()
ACTIVE_JOBS: dict[str, GraphJob] = {}
RERUN_LOCK = Lock()


def _rerun_reason(phase: str, status: str, state: dict[str, Any]) -> str | None:
    """Expose recoverable stage failures without treating review blockers as failures."""
    if status == "failed":
        return "This stage failed. You can rerun it with the same inputs."
    if status in {"cancelled", "interrupted"}:
        return f"This stage was {status}. You can rerun it with the same inputs."
    if status != "completed":
        return None
    if (phase == "evidence" and state.get("research_errors")) or (
        phase == "discovery" and state.get("discovery_errors")
    ):
        return "One or more searches failed. You can use the available results or rerun this stage."
    if phase == "section_regeneration" and state.get("section_regeneration_warning"):
        return "No replacement draft was returned. You can rerun this section."
    if phase == "finalizing" and (state.get("image_errors") or any(
        warning.startswith("Image planning skipped:") for warning in state.get("research_errors", [])
    )):
        return "The article is available, but image generation did not finish. You can rerun this stage."
    return None


def _jsonable(value: Any) -> Any:
    """Convert Pydantic models, tuples, and Paths into API-safe JSON values."""
    return jsonable_encoder(value, custom_encoder={Path: str})


def _snapshot_response(snapshot: dict[str, Any]) -> RunSnapshotResponse:
    """Normalize live job snapshots and persisted records into one response shape."""
    state = snapshot.get("current_state") or snapshot.get("state") or {}
    return RunSnapshotResponse(
        run_id=snapshot.get("id") or snapshot.get("run_id"),
        phase=snapshot["phase"],
        status=snapshot["status"],
        elapsed_seconds=float(snapshot.get("elapsed_seconds", 0.0)),
        current_state=_jsonable(state),
        error=snapshot.get("error"),
        rerun_reason=_rerun_reason(snapshot["phase"], snapshot["status"], state),
        node_counts=_jsonable(snapshot.get("node_counts", {})),
        logs=list(snapshot.get("logs", [])),
        metrics=_jsonable(snapshot.get("metrics", {})),
    )


def _get_snapshot(run_id: str) -> RunSnapshotResponse:
    """Return a live job snapshot, falling back to the durable run registry."""
    job = ACTIVE_JOBS.get(run_id)
    if job is not None:
        return _snapshot_response(job.snapshot())

    record = run_store.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return _snapshot_response(record)


def _state_for_next_phase(run_id: str, *allowed_phases: str) -> dict[str, Any]:
    """Load raw typed terminal state before starting the next approved phase."""
    job = ACTIVE_JOBS.get(run_id)
    if job is not None:
        snapshot = job.snapshot()
        status = snapshot["status"]
        phase = snapshot["phase"]
        state = snapshot["current_state"]
    else:
        record = run_store.get_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        status = record["status"]
        phase = record["phase"]
        state = record["state"]

    if status not in TERMINAL_JOB_STATUSES:
        raise HTTPException(
            status_code=409,
            detail="Run is still active. Wait for it to finish before approval.",
        )
    if status != "completed":
        raise HTTPException(
            status_code=409,
            detail=f"Run must be completed before approval; current status is {status}.",
        )
    if phase not in allowed_phases:
        raise HTTPException(status_code=409, detail=f"This action requires a completed {' or '.join(allowed_phases)} run, not {phase}.")
    return dict(state)


def _start_phase(graph: Any, state: dict[str, Any], phase: str) -> RunStartResponse:
    """Start a graph phase and remember it for live polling."""
    run_id = uuid4().hex
    if phase == "finalizing":
        state = {**state, "article_version_id": run_id}
    job = GraphJob(graph, state, phase, run_id=run_id, store=run_store).start()
    ACTIVE_JOBS[job.id] = job
    snapshot = job.snapshot()
    return RunStartResponse(
        run_id=snapshot["id"],
        phase=snapshot["phase"],
        status=snapshot["status"],
    )


@app.get("/health")
def health() -> dict[str, str]:
    """Return a basic liveness response for the React dev server."""
    return {"status": "ok"}


@app.post("/runs/evidence", response_model=RunStartResponse)
def start_evidence_run(payload: StartEvidenceRequest) -> RunStartResponse:
    """Start routing plus optional research for a new blog topic."""
    return _start_phase(
        evidence_app,
        initial_state(payload.topic, payload.as_of, payload.recency_days, payload.research_mode),
        "evidence",
    )


@app.post("/runs/discovery", response_model=RunStartResponse)
def start_discovery_run(payload: StartDiscoveryRequest) -> RunStartResponse:
    """Discover and rank technical topics using the shared agent graph."""
    state = discovery_state(payload.seed_topic, payload.as_of.isoformat(), payload.lookback_days, payload.max_ideas)
    return _start_phase(discovery_app, state, "discovery")


@app.get("/runs", response_model=list[RunSnapshotResponse])
def list_runs(limit: int = 20) -> list[RunSnapshotResponse]:
    """List recent persisted runs for the React sidebar."""
    safe_limit = max(1, min(limit, 100))
    return [_snapshot_response(record) for record in run_store.list_runs(safe_limit)]


@app.get("/runs/{run_id}", response_model=RunSnapshotResponse)
def get_run(run_id: str) -> RunSnapshotResponse:
    """Fetch the latest state for a live or persisted run."""
    return _get_snapshot(run_id)


@app.get("/runs/{run_id}/progress", response_model=RunProgressResponse)
def get_progress(run_id: str, after: int = Query(0, ge=0)) -> RunProgressResponse:
    """Fetch status and new log entries without sending draft content."""
    job = ACTIVE_JOBS.get(run_id)
    if job is not None:
        return RunProgressResponse(**job.progress(after))
    record = run_store.get_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    logs = record["logs"]
    offset = after if after <= len(logs) else 0
    return RunProgressResponse(
        run_id=run_id, phase=record["phase"], status=record["status"],
        elapsed_seconds=record.get("elapsed_seconds", 0), error=record.get("error"),
        log_offset=offset, logs=logs[offset:], metrics=record["metrics"],
    )


def _final_article(run_id: str) -> tuple[dict[str, Any], str, Path]:
    """Find a completed article and its own image directory."""
    record = run_store.get_run(run_id)
    if record is None or record["status"] != "completed":
        raise HTTPException(status_code=404, detail="Completed article not found.")
    state = record["state"]
    markdown = state.get("final") or ""
    blog_id = str(state.get("blog_id") or "")
    if not markdown or not blog_id.isascii() or not blog_id.isalnum():
        raise HTTPException(status_code=404, detail="Completed article not found.")
    plan = state.get("plan")
    title = getattr(plan, "blog_title", None) or state.get("topic") or "blog"
    images_dir = IMAGES_ROOT / safe_slug(title) / blog_id
    version = state.get("article_version_id")
    if version:
        if version != run_id or not version.isascii() or not version.isalnum():
            raise HTTPException(status_code=404, detail="Completed article version not found.")
        images_dir /= version
    return state, markdown, images_dir


@app.get("/runs/{run_id}/image")
def get_article_image(run_id: str, path: str = Query(...)) -> FileResponse:
    """Serve an image referenced by this article, confined to its image folder."""
    _, _, images_dir = _final_article(run_id)
    source = PurePosixPath(path)
    expected = ("output", "images", *images_dir.relative_to(IMAGES_ROOT).parts)
    if source.parts[:-1] != expected or source.name == ".." or "\\" in path or ":" in path or not is_within(images_dir, IMAGES_ROOT):
        raise HTTPException(status_code=404, detail="Image not found.")
    image = images_dir / source.name
    mime, _ = mimetypes.guess_type(image.name)
    if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"} or not is_within(image, images_dir) or not image.is_file():
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(image, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/runs/{run_id}/bundle")
def download_article_bundle(run_id: str) -> StreamingResponse:
    """Download Markdown with image paths that resolve inside the ZIP."""
    state, markdown, images_dir = _final_article(run_id)
    title = getattr(state.get("plan"), "blog_title", None) or state.get("topic") or "blog"
    slug = safe_slug(title)
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{slug}.md", markdown)
        if images_dir.is_dir() and is_within(images_dir, IMAGES_ROOT):
            for image in sorted(images_dir.iterdir()):
                mime, _ = mimetypes.guess_type(image.name)
                if image.is_file() and is_within(image, images_dir) and mime in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
                    archive.write(image, arcname=f"output/images/{image.relative_to(IMAGES_ROOT).as_posix()}")
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{slug}_bundle.zip"',
    })


@app.delete("/runs/{run_id}/blog")
def delete_saved_blog(run_id: str) -> dict[str, int]:
    """Delete an inactive blog and its generated files across all phases."""
    try:
        deleted_runs = delete_blog_record(
            run_id, store=run_store, active_jobs=ACTIVE_JOBS,
            runs_root=RUNS_ROOT, images_root=IMAGES_ROOT,
        )
    except BlogNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except BlogDeleteConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"deleted_runs": deleted_runs}


@app.delete("/runs/{run_id}/discovery")
def delete_discovery_run(run_id: str) -> dict[str, int]:
    job = ACTIVE_JOBS.get(run_id)
    if job and job.snapshot()["status"] not in TERMINAL_JOB_STATUSES:
        raise HTTPException(status_code=409, detail="Wait for the run to finish before deleting.")
    try:
        deleted = run_store.delete_discovery(run_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if not deleted:
        raise HTTPException(status_code=404, detail="Discovery run not found.")
    ACTIVE_JOBS.pop(run_id, None)
    return {"deleted_runs": 1}


@app.post("/runs/{run_id}/cancel", response_model=RunSnapshotResponse)
def cancel_run(run_id: str) -> RunSnapshotResponse:
    """Cancel an active background graph job."""
    job = ACTIVE_JOBS.get(run_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Active run not found.")
    job.cancel()
    return _snapshot_response(job.snapshot())


@app.post("/runs/{run_id}/rerun", response_model=RunStartResponse)
def rerun_stage(run_id: str) -> RunStartResponse:
    """Start a fresh attempt at the same phase, preserving the previous run."""
    with RERUN_LOCK:
        record = run_store.get_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        phase, status, state = record["phase"], record["status"], record["state"]
        graph = {
            "evidence": evidence_app,
            "planning": planning_app,
            "writing": writing_app,
            "section_regeneration": section_draft_regeneration_app,
            "finalizing": finalizing_app,
            "discovery": discovery_app,
        }.get(phase)
        if graph is None or not _rerun_reason(phase, status, state):
            raise HTTPException(status_code=409, detail="This stage does not have a failure to rerun.")
        blog_id = state.get("blog_id")
        if blog_id and any(row["status"] in {"created", "running", "cancelling"}
                           for row in run_store.get_blog_runs(blog_id)):
            raise HTTPException(status_code=409, detail="Wait for the active stage of this blog to finish.")
        try:
            inputs = rerun_inputs(phase, state)
        except (KeyError, ValueError) as error:
            raise HTTPException(status_code=409, detail="The saved run is missing inputs required to rerun.") from error
        return _start_phase(graph, inputs, phase)


@app.post("/runs/{run_id}/approve-sources", response_model=RunStartResponse)
def approve_sources(
    run_id: str,
    payload: EvidenceApprovalRequest,
) -> RunStartResponse:
    """Start outline generation from human-approved sources."""
    state = _state_for_next_phase(run_id, "evidence")
    return _start_phase(
        planning_app,
        _state_with_evidence(state, payload.evidence),
        "planning",
    )


@app.post("/runs/{run_id}/approve-outline", response_model=RunStartResponse)
def approve_outline(
    run_id: str,
    payload: OutlineApprovalRequest,
) -> RunStartResponse:
    """Start section draft generation from a human-approved outline."""
    state = _state_for_next_phase(run_id, "planning")
    return _start_phase(writing_app, _state_with_plan(state, payload.plan), "writing")


def _reviewed_sections(state: dict, drafts: list[SectionDraft], *, allow_blank: bool = False) -> dict:
    expected = {task.id for task in state["plan"].tasks}
    seen: set[int] = set()
    issues = []
    for draft in drafts:
        if draft.task_id in seen:
            issues.append(f"Duplicate section {draft.task_id}.")
        if draft.task_id not in expected:
            issues.append(f"Unknown section {draft.task_id}.")
        if not allow_blank and not draft.markdown.strip():
            issues.append(f"Section {draft.task_id} is blank.")
        seen.add(draft.task_id)
    if expected - seen:
        issues.append(f"Missing sections: {sorted(expected - seen)}.")
    if issues:
        raise HTTPException(status_code=422, detail=" ".join(issues))
    return _state_with_sections(state, [(s.task_id, s.markdown) for s in drafts])


@app.post("/runs/{run_id}/regenerate-section", response_model=RunStartResponse)
def regenerate_section(
    run_id: str,
    payload: RegenerateSectionRequest,
) -> RunStartResponse:
    """Regenerate one section draft while preserving reviewed edits."""
    state = _state_for_next_phase(run_id, "writing", "section_regeneration")
    if payload.sections is not None:
        state = _reviewed_sections(state, payload.sections, allow_blank=True)
    state.pop("section_regeneration_warning", None)
    if not any(task.id == payload.target_task_id for task in state["plan"].tasks):
        raise HTTPException(status_code=422, detail="Unknown section selected for regeneration.")
    state["target_task_id"] = payload.target_task_id
    return _start_phase(
        section_draft_regeneration_app,
        state,
        "section_regeneration",
    )


def _section_readiness(reviewed: dict) -> list[SectionReadiness]:
    approved = {
        index: section_parser.normalizeLink(item.url)
        for index, item in enumerate(reviewed.get("evidence", []))
        if item.url.lower().startswith(("http://", "https://"))
    }
    sections = dict(reviewed["sections"])
    checks = []
    for task in reviewed["plan"].tasks:
        tokens = section_parser.parse(sections[task.id])
        links = {child.attrGet("href") for token in tokens for child in token.children or []
                 if child.type == "link_open"}
        checks.append(SectionReadiness(
            task_id=task.id, has_body=has_section_body(tokens), requires_citations=task.requires_citations,
            linked_source_indexes=[index for index, url in approved.items() if url in links],
        ))
    return checks


@app.post("/runs/{run_id}/check-sections", response_model=list[SectionReadiness])
def check_sections(run_id: str, payload: SectionsApprovalRequest) -> list[SectionReadiness]:
    """Check the current editor drafts without saving or generating anything."""
    state = _state_for_next_phase(run_id, "writing", "section_regeneration")
    return _section_readiness(_reviewed_sections(state, payload.sections, allow_blank=True))


@app.post("/runs/{run_id}/approve-sections", response_model=RunStartResponse)
def approve_sections(run_id: str, payload: SectionsApprovalRequest) -> RunStartResponse:
    """Start final article assembly from human-approved section drafts."""
    state = _state_for_next_phase(run_id, "writing", "section_regeneration")
    reviewed = _reviewed_sections(state, payload.sections)
    titles = {task.id: task.title for task in state["plan"].tasks}
    issues = []
    for check in _section_readiness(reviewed):
        label = f"Section {check.task_id} ({titles[check.task_id]})"
        if not check.has_body:
            issues.append(f"{label} needs draft text. Regenerate it or add the section body.")
        if check.requires_citations and not check.linked_source_indexes:
            issues.append(f"{label} needs an approved citation that supports its text.")
    if issues:
        raise HTTPException(status_code=422, detail=" ".join(issues))
    return _start_phase(finalizing_app, reviewed, "finalizing")
