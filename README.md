## SortingHat — Local File Organizer

SortingHat organizes files on **Windows, Linux, and folders synced from Android**. Everything runs **locally and offline**. ML is **optional** — the core install has no PyTorch dependency.

- **CLI first** — scriptable, automatable, SSH-friendly
- **Optional GUI** — same engine, PySide6 desktop app
- **Rule-based** sorting (extension, date, size, platform/app)
- **Optional semantic topics** via `sortinghat[ai]` embeddings (MiniLM)
- **Duplicate detection** — BLAKE3 pipeline, report-only by default
- **Multi-run undo** — transaction history in `.sortinghat/history.json`
- **Storage analytics** — read-only `analyze` command

---

### Safety first

1. **Always dry-run first:** `sortinghat organize ./in ./out --dry-run`
2. **Undo is transaction-based:** each real run records a `run_id` under `DEST/.sortinghat/history.json`
3. **Preview undo:** `sortinghat undo --dest ./out --preview`
4. **Duplicates are never deleted** — detection is report-only

---

### Install

```powershell
cd D:\Workflow\sortinghat
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

Optional extras:

```powershell
pip install -e ".[ai]"      # semantic mode (torch + sentence-transformers)
pip install -e ".[media]"   # EXIF / ID3 metadata
pip install -e ".[gui]"       # PySide6 desktop app
pip install -e ".[dev]"       # pytest + ruff
```

Linux/macOS: use `source .venv/bin/activate` and `:` instead of `;` in PyInstaller paths.

---

### CLI usage

```powershell
# Preview (recommended first)
python -m sortinghat organize C:\Users\You\Downloads C:\Users\You\Sorted --dry-run

# By type only (default — no ML)
python -m sortinghat organize ./in ./out -m file_type

# Combine modes
python -m sortinghat organize ./in ./out -m file_type -m date -m app

# Semantic topics (requires [ai])
python -m sortinghat organize ./in ./out -m semantic --skip-semantic-mb 25

# EXIF/ID3 enrichment (requires [media])
python -m sortinghat organize ./in ./out -m date --enrich-media

# Duplicate report (read-only)
python -m sortinghat duplicates ~/Downloads --json

# Storage analytics
python -m sortinghat analyze ~/Downloads

# Transaction history
python -m sortinghat history --dest ~/Sorted

# Undo last run (preview first)
python -m sortinghat undo --dest ~/Sorted --preview
python -m sortinghat undo --dest ~/Sorted
python -m sortinghat undo --dest ~/Sorted --run-id abc123

# JSON output for scripts
python -m sortinghat organize ./in ./out --dry-run --json
```

**Modes:** `file_type`, `date`, `app`, `size`, `semantic` (semantic is **off** unless explicitly requested)

---

### Project layout

```text
sortinghat/
  scanner.py          # multi-threaded scan + FileMetadata
  classifier.py       # rule-based path building
  dedupe.py           # BLAKE3 duplicate detection
  history.py          # transaction undo store
  analytics.py        # analyze command
  metadata.py         # EXIF / ID3 ([media])
  semantic.py         # embeddings ([ai])
  organizer.py        # pipeline orchestration
  moves.py            # safe cross-volume moves
  cli/commands.py
  gui/
  data/
    rules.json
    defaults.json     # semantic_labels configurable here
```

Override config with `SORTINGHAT_CONFIG_DIR` pointing at a folder containing `rules.json` and `defaults.json`.

---

### Semantic labels (config-driven)

Edit `config/defaults.json`:

```json
"semantic_labels": [
  {"name": "Work", "threshold": 0.40},
  {"name": "Personal", "threshold": null}
]
```

`null` threshold uses the global `confidence_threshold`.

---

### GUI

```powershell
pip install -e ".[gui]"
python main.py
```

Dry run is checked by default in the GUI.

---

### Development

```powershell
pip install -e ".[dev]"
pytest
ruff check sortinghat tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

---

### License

MIT — see [LICENSE](LICENSE).
