Additional README Details

Features

- Routes topics between closed-book, hybrid, and open-book workflows.
- Discovers trending technical subjects and under-served article angles.
- Ranks discovery ideas by freshness, grounded evidence, and content-gap strength.
- Performs optional web research with Tavily and requests source dates (estimated publication or update dates when available).
- Runs bounded Tavily searches concurrently with retries, timeouts, and visible partial-failure warnings.
- Rejects research URLs that were not present in the original search results.
- Adds a human-in-the-loop evidence review step to approve, remove, edit, or add sources.
- Produces an editable outline before any section writers run.
- Runs section writers in parallel after outline approval.
- Adds a human-in-the-loop section review step before final Markdown is built.
- Allows each generated section to be edited or regenerated before final approval.
- Supports cooperative cancellation with live per-agent progress.
- Persists graph checkpoints, run state, metrics, logs, and status in SQLite.
- Regenerates one selected section without rewriting the others.
- Displays token usage, latency, and LLM calls.
- Merges sections into a complete Markdown article.
- Plans and generates up to three technical images with Gemini.
- Displays the plan, evidence, Markdown preview, images, and execution logs.
- Saves generated blogs locally and allows previous Markdown files to be loaded.
- Downloads Markdown, images, or a combined ZIP bundle.

Project Structure

multi-agent-blog-writing/
|-- frontend/           # Bun server and React/TypeScript UI
|   |-- Dockerfile
|   |-- package.json
|   |-- bun.lock
|   |-- server.ts
|   |-- proxy.ts
|   |-- index.html
|   `-- src/
|-- backend/            # Run Python commands from this directory
|   |-- Dockerfile
|   |-- .env            # Local credentials, not committed
|   |-- api/            # FastAPI routes and schemas
|   |-- blog_writer/    # Shared workflow and agents
|   |-- data/           # SQLite database
|   |-- output/         # Generated articles and images
|   |-- bwa_backend.py
|   `-- requirements.txt
|-- tests/              # Automated backend and frontend suites
|-- docker-compose.yml
`-- README.md

Usage

Use the Workspace selector in the React sidebar to switch between Blog Writer and Topic Discovery.

Token Tuning

Edit backend/config.py to choose models and tune generation. It contains sampling settings, timeout and retry defaults, research limits, section count, and target words per section.

Discover topics:

1. Open Topic Discovery.
2. Enter a technology or domain such as AI agents or platform engineering.
3. Choose a freshness window and the number of ideas to return.
4. Click Discover and rank topics.
5. Compare overall, freshness, evidence, and content-gap scores.
6. Inspect the grounded source links for each idea.
7. Click Write this topic to transfer the 4-5 word title into the blog writer.

Discovery uses two recent-news searches and three broader technical searches. The gap analyst can only attach URLs returned by those searches. Final ranking is deterministic:

overall score = 45% freshness + 40% evidence strength + 15% content-gap strength

Discovery runs use the same SQLite checkpoints, cancellation, and metrics as blog-generation runs.

Write a blog:

1. Enter a technical blog topic in the sidebar.
2. Select the date used for recency-sensitive research.
3. Click Gather evidence.
4. Review researched sources, remove weak sources, edit metadata, or add manual sources.
5. Click Approve sources and generate outline.
6. Edit the title, metadata, sections, bullets, word targets, and task flags.
7. Click Write section drafts.
8. Follow live agent progress or cancel the active generation.
9. In Section review, select a section to edit or preview it. Use Next blocker to find missing drafts or citations. Select any number of approved source blocks and use Insert selected citations to add them together.
10. Click Approve and build article when all sections are ready. A linked citation still needs human verification.
11. Review and download the Markdown, images, or combined bundle.

Run the React frontend:

1. Change to the backend directory and install Python dependencies with python -m pip install -r requirements.txt.
2. Start the API with uvicorn api.main:app --reload.
3. In a second terminal at the repository root, run cd frontend.
4. Install Bun 1.4.3+ if needed, then run bun install.
5. Run bun run dev.
6. Open the Bun frontend URL, normally http://localhost:5173.

Set API_BASE_URL in frontend/.env before bun run dev if the API is not running at http://127.0.0.1:8000. Bun's native server in frontend/server.ts bundles React and proxies /api/* requests to this backend.

Optional UI Design Skill: UI UX Pro Max (Codex)

UI UX Pro Max is a Codex skill for reviewing layout, typography, accessibility,
and responsive design. It is not installed with pip or required by the app.
Its search script uses the Python standard library and runs in the existing venv.

From the repository root in PowerShell, set the Python executable:

    $python = 'D:\code\.venv\Scripts\python.exe'
    & $python --version

Activation is optional. You can run
    & 'D:\code\.venv\Scripts\Activate.ps1'
if PowerShell allows it. If script execution is blocked, use $python directly as
shown here; you do not need to change execution policy.

Install for a fresh checkout with Codex's built-in skill installer:

    $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
    $installer = Join-Path $codexHome 'skills\.system\skill-installer\scripts\install-skill-from-github.py'
    & $python $installer --repo nextlevelbuilder/ui-ux-pro-max-skill --ref v2.15.0 --path .claude/skills/ui-ux-pro-max --dest .agents/skills --method download

Alternatively, if Node.js and npm are installed, use the upstream installer
from the repository root: npx ui-ux-pro-max-cli init --ai codex
Use only one installer. The skill belongs under .agents/skills/ui-ux-pro-max.

Verify the skill with a local query that does not edit the app:

    & $python -B -X utf8 '.\.agents\skills\ui-ux-pro-max\scripts\search.py' 'keyboard focus navigation' --domain ux -n 3

Start a new Codex turn and ask: "Use UI UX Pro Max to audit the Blog Writer
sidebar and workflow header on desktop and mobile. Keep the approval workflow
unchanged and propose improvements before editing code."

Source: https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/releases/tag/v2.15.0

New finalizations save Markdown under output/runs/<blog-id>/<finalization-run-id>/article.md and images under output/images/<blog-slug>/<blog-id>/<finalization-run-id>/. Older runs still use their original locations.

Blog Writer supports Auto, Always search, and No web search. An explicit freshness window applies whenever research runs. During section review, Claim review flags likely numbers, quotes, and comparisons for human review next to approved source excerpts. Review marks are saved in the browser for that draft; they are not automatic fact checks or an approval requirement.

The Workflow history panel lists recent SQLite-backed operations. Completed runs can be reopened. The database stores the plan, evidence, completed sections, metrics, logs, elapsed time, errors, and run status.

Cancellation is cooperative: it takes effect after the currently active external API request returns. Completed sections are not published as a final result for a cancelled job.

Running the Backend Directly

The compiled LangGraph application is available as:

from bwa_backend import app

config = {"configurable": {"thread_id": "unique-run-id"}}
result = app.invoke(inputs, config)

The input must contain the complete graph state defined in blog_writer/models.py. A unique thread_id is required because the graph is compiled with SQLite checkpointing. Reusing a thread ID continues that thread's saved state.

The interface uses focused graph entrypoints from blog_writer.graph:

- evidence_app for routing, optional Tavily research, and the source-review checkpoint
- planning_app for creating an outline from human-approved evidence
- writing_app for approved-outline fan-out and section draft generation
- section_draft_regeneration_app for replacing one draft section before finalization
- finalizing_app for merging approved section drafts, planning images, and saving artifacts
- section_regeneration_app for replacing one section after finalization and rebuilding the article

The FastAPI adapter exposes the same human checkpoints for React:

- POST /runs/evidence starts routing and optional research
- GET /runs/{run_id} polls job status and current state
- POST /runs/{run_id}/approve-sources starts outline generation
- POST /runs/{run_id}/approve-outline starts section draft generation
- POST /runs/{run_id}/regenerate-section rewrites one section draft
- POST /runs/{run_id}/approve-sections builds the final article
- POST /runs/{run_id}/rerun starts a new attempt for a failed, interrupted,
  cancelled, or eligible partially completed stage without repeating earlier approvals

Persistence

The default database is backend/data/blog_writer.sqlite3 (data/blog_writer.sqlite3 when running from backend). Its write-ahead log files are created beside it while the application is running. These files are excluded by .gitignore.

LangGraph writes a state checkpoint after each graph step. A separate blog_runs table in the same database stores UI-oriented metadata and metrics. If the process stops while a job is marked as running, the next application process marks it as interrupted.

SQLite is appropriate for this local application and lightweight synchronous workloads. For a multi-server production deployment, migrate the checkpointer and run registry to PostgreSQL.

Tests

From the repository root, run:

python -m pytest -q
bun run --cwd frontend test
python -m pip check

Troubleshooting

Missing LangGraph or LangChain modules

Confirm that packages were installed into the same interpreter used to run the API:

python -m pip install -r requirements.txt
python -c "import langgraph, langchain_core, langchain_groq"

No research evidence

Research is skipped for evergreen topics. For research-enabled topics, Tavily failures are reported with the query that failed instead of being silently ignored. If useful sources are missing, add manual sources in the evidence review table before generating the outline.

Images are not generated

Image planning and generation are currently disabled. To re-enable them, set ENABLE_ARTICLE_IMAGES to True in backend/config.py, confirm that GOOGLE_API_KEY is configured, and restart the backend. Failed images are omitted from the article.
