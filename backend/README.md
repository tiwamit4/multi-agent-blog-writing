# Python backend

This folder contains the FastAPI service and blog-writing agents. Run the
backend development commands below from this directory.

Keep `GROQ_API_KEY`, `TAVILY_API_KEY`, and `GOOGLE_API_KEY` in `.env` here.

Groq is the primary text provider. On connection errors, timeouts, rate limits,
server errors, or two invalid structured responses, the backend sends that
step's prompt and evidence to `GEMINI_TEXT_FALLBACK_MODEL` (set in `config.py`)
using `GOOGLE_API_KEY`. Image generation is configured separately.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn api.main:app --reload
```

The API listens at http://localhost:8000.

Run `python -m pytest` from the repository root to execute `tests/backend/`.
Application database files live in `data/` and generated articles and images in
`output/`.

To run the API and Bun frontend in containers, run
`docker compose up --build -d` from the repository root.
