# Tests

From the repository root, with the backend Python environment activated and
the frontend dependencies installed:

```powershell
python -m pytest -q
bun run --cwd frontend test
```

- `backend/`: Python workflow, API, and persistence tests with temporary SQLite storage.
- `frontend/`: React and Bun tests using the dependencies installed in `frontend/`.
- `manual/`: Local, Git-ignored Gemini probe notebooks, when present. Running them
  uses the configured Google API key and can consume quota. They are not part of
  either automated suite.
