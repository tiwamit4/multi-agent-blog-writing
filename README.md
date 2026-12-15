# Multi-Agent Blog Writing

A React and FastAPI application that uses LangGraph agents to research, plan, write, and illustrate technical blog posts.

## Workflow

```text
Topic
  |
  v
Router ---- closed book -------------------+
  |                                        |
  +---- hybrid/open book ---> Research     |
                               |           |
                               v           v
                             Human Evidence Review
                                      |
                            Orchestrator / Planner
                                      |
                              Human Outline Review
                                      |
                               Parallel Workers
                                      |
                              Human Section Review
                                      |
                              Merge Blog Sections
                                      |
                                Plan Images
                                      |
                         Generate and Place Images
                                      |
                               Final Markdown
```

## Requirements

- Python 3.12 recommended
- A Groq API key
- Tavily and Google API keys for research and image generation
- For local frontend development: [Bun](https://bun.com/docs/installation) 1.4.3+

## Project Layout

```text
frontend/           Bun server and React/TypeScript UI
backend/            Python API and agents
  api/              FastAPI endpoints
  config.py         Model names, sampling, and workflow limits
  blog_writer/      Shared workflow and integrations
  .env              API keys (local only)
  data/             SQLite database
  output/           Generated articles and images
tests/              Backend and frontend test suites
docker-compose.yml  Starts frontend and backend together
```

## Installation

```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

For macOS or Linux, activate the environment with:

```bash
source .venv/bin/activate
```

## Environment Variables

The root `.env` configures local ports for `python main.py` and Docker Compose.
On a fresh checkout, copy `.env.example` to `.env`:

```dotenv
API_PORT=8000
FRONTEND_PORT=5173
```

Open the frontend on `FRONTEND_PORT`. With `main.py`, Bun forwards browser
requests from `/api/*` to FastAPI on `API_PORT`; you only set that port once.
Restart the launcher after changing either value. Keep credentials out of this file.

Create `backend/.env` with your API keys:

```dotenv
GROQ_API_KEY=your_groq_api_key
TAVILY_API_KEY=your_tavily_api_key
GOOGLE_API_KEY=your_google_api_key

# Optional LangSmith tracing
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=your_langsmith_api_key
LANGSMITH_PROJECT=multi-agent-blog-writing
LANGSMITH_ENDPOINT=https://api.smith.langchain.com

# Optional: defaults to data/blog_writer.sqlite3
BLOG_WRITER_DB_PATH=data/blog_writer.sqlite3
```

Do not commit the `.env` file or expose real API keys.

## Run Both Services with Docker

Install and start Docker Desktop with Linux containers enabled. Keep your API
keys in `backend/.env` as described above, then run from the project
root:

```bash
docker compose up --build -d
```

Open `http://localhost:5173` for the Bun/React frontend, or
`http://localhost:8000/docs` for the FastAPI documentation. The frontend forwards
API requests to the backend container and starts after its health check passes.

The Docker backend stores its database and generated output in the `backend-data`
and `backend-output` named volumes. These survive `docker compose down` and
container rebuilds, but are separate from the local `backend/data/` and
`backend/output/` folders used by the local API. Do not use `docker compose down -v`
if you want to keep the blogs saved in Docker.
API keys are loaded into the backend at runtime; `.env` files are excluded from
both image build contexts.

View logs or stop both services:

```bash
docker compose logs -f
docker compose down
```

Stop any locally running API or frontend using ports 8000 or 5173 before starting
Compose. Rebuild with `docker compose up --build -d` after code changes.

## Run the React Frontend

For local development, activate the Python environment with the backend
dependencies installed, run `bun install` once in `frontend/`, then start both
services from the repository root:

```bash
python main.py
```

Open http://localhost:5173. Both services log to this terminal; press Ctrl+C
to stop them. If the default ports are busy, use
`python main.py --api-port 8001 --frontend-port 5174`.

Alternatively, start the API and React app in separate terminals:

```bash
cd backend
python -m uvicorn api.main:app --reload
```

```bash
cd frontend
bun install
bun run dev
```

The React app talks to the API at `http://localhost:8000` by default.

Open `http://localhost:5173` for the React frontend. Select Blog Writer or
Topic Discovery from the Workspace control in the sidebar. Discovery ideas can
be passed directly to Blog Writer with "Write this topic". `frontend/server.ts` uses
Bun's native HTTP server and HTML bundler to serve React, with hot reloading.
Browser requests to `/api/*` are forwarded to the existing Python API.
In the Blog Writer sidebar, use **Past blogs** to open finished articles or
**Workflow history** to revisit saved stages. On mobile, both are under **History**.
**+ New article** opens a fresh form in the writing workspace without removing
any saved work.
Use **Rerun stage** after a failure or interruption to repeat just that stage
with its saved inputs. Previous attempts remain in history.
Deleting a blog from either section requires confirmation and removes its saved
runs and output.
New articles put numbered citations in the text and keep approved source links
under **Sources** at the end. Open a finished blog to see its preview. **Download ZIP**
includes the Markdown and generated images with working relative image paths.
Only when starting Bun separately, set `API_BASE_URL` in `frontend/.env` to change the backend URL.
After installing Bun on Windows, reopen PowerShell so `bun` is available on PATH.

## Tests

After installing both sets of dependencies, run from the repository root:

```bash
python -m pytest -q
bun run --cwd frontend test
```

The suites live in `tests/backend/` and `tests/frontend/`. Backend tests use a
temporary SQLite database. Frontend tests use the existing frontend dependencies.

To verify a reproducible frontend build:

```bash
cd frontend
bun install --frozen-lockfile
bun run test
bun run build
bun run start
```
