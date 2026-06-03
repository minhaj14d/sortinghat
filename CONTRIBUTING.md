# Contributing to SortingHat

Thank you for contributing. SortingHat is a **local-first, privacy-first** file organizer. Keep changes small, testable, and deterministic.

## Development setup

```powershell
cd D:\Workflow\sortinghat
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

Optional extras:

```powershell
pip install -e ".[ai]"      # semantic mode
pip install -e ".[media]"   # EXIF / ID3
pip install -e ".[gui]"     # desktop UI
```

## Running tests

```powershell
pytest
ruff check sortinghat tests
```

Tests use temporary directories only — no real user folders are touched.

## Design principles

1. **Local-first** — no cloud APIs at runtime.
2. **Safety** — dry-run is the recommended default; undo must remain reliable.
3. **Deterministic** — prefer rules and metadata over ML.
4. **Optional AI** — semantic mode lives behind `[ai]`; core install must stay lightweight.
5. **No scope creep** — no agents, vector DBs, or LLM pipelines.

## Adding a sort mode

1. Add mode name to `VALID_MODES` in `sortinghat/organizer.py`.
2. Implement logic in `sortinghat/classifier.py`.
3. Wire CLI flag in `sortinghat/__main__.py` and GUI checkboxes in `sortinghat/gui/main_window.py`.
4. Add pytest coverage.

## Pull requests

- One focused change per PR when possible.
- Include tests for behavior changes.
- Update README if CLI or install steps change.
- Do not commit secrets or personal file paths from local testing.

## Code style

- Python 3.11+
- Ruff for lint (`line-length = 100`)
- Type hints on public APIs
- Minimal comments — code should explain itself
