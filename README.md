## SortingHat — Local AI File Organizer

SortingHat organizes files on **Windows, Linux, and folders synced from Android** (Downloads, MTP copies, etc.). Everything runs **locally and offline** after the small AI model is cached once.

- **CLI first** — scriptable, automatable, SSH-friendly
- **Optional GUI** — same engine, PySide6 desktop app
- **Rule-based** sorting (extension, date, size, platform/app)
- **Semantic topics** via compact `all-MiniLM-L6-v2` embeddings (CPU)

No cloud APIs at runtime.

---

### Project layout

```text
sortinghat/
  main.py                 # GUI shortcut (same as: python -m sortinghat gui)
  pyproject.toml
  requirements.txt        # core + AI
  requirements-gui.txt    # adds PySide6
  config/                 # optional overrides (see sortinghat/data/ for defaults)
  sortinghat/             # Python package — all logic lives here
    __main__.py           # CLI entry
    scanner.py
    classifier.py
    semantic.py           # local embedding model
    text_extraction.py
    organizer.py
    platforms.py          # Windows / Linux / Android extension hints
    paths.py
    data/
      rules.json          # extension → category (edit or override)
      defaults.json       # model name, thresholds
    cli/
      commands.py
    gui/
      app.py
      main_window.py
```

**Where to change things**

| Goal | File |
|------|------|
| Add file types / categories | `config/rules.json` or `sortinghat/data/rules.json` |
| Change AI model or thresholds | `config/defaults.json` |
| Add a sort mode | `sortinghat/classifier.py` + CLI/GUI flags |
| Swap semantic engine | `sortinghat/semantic.py` |
| CLI behavior | `sortinghat/cli/commands.py` |
| Desktop UI | `sortinghat/gui/main_window.py` |

Set `SORTINGHAT_CONFIG_DIR` to a folder containing your own `rules.json` and `defaults.json` without touching the repo.

---

### Install

```powershell
cd D:\Workflow\sortinghat
python -m venv .venv
.venv\Scripts\activate
pip install --upgrade pip
pip install -e .
pip install -r requirements-gui.txt   # only if you want the GUI
```

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
pip install -r requirements-gui.txt
```

The first semantic run downloads `sentence-transformers/all-MiniLM-L6-v2` (~90MB). Later runs are offline.

---

### CLI usage

```powershell
# Preview (recommended first)
python -m sortinghat organize C:\Users\You\Downloads C:\Users\You\Sorted --dry-run

# By type only
python -m sortinghat organize ./in ./out -m file_type

# Combine modes
python -m sortinghat organize ./in ./out -m file_type -m date -m app

# Semantic topics (txt, md, docx, pdf under size limit)
python -m sortinghat organize ./in ./out -m file_type -m semantic --skip-semantic-mb 25

# JSON for scripts
python -m sortinghat organize ./in ./out --dry-run --json

# Undo last real run
python -m sortinghat undo --dest C:\Users\You\Sorted

# List categories
python -m sortinghat rules
```

After `pip install -e .`, you can also run `sortinghat organize ...`.

**Modes:** `file_type`, `date`, `app`, `size`, `semantic`

`app` maps extensions to coarse groups (Office, Developer, **Android**, **Linux**, **Windows**, etc.) — useful for mixed folders from phone + PC.

---

### GUI usage

```powershell
python main.py
# or
python -m sortinghat gui
```

Same options as before: source/destination, modes, dry run, undo, dark mode.

---

### Organization behavior

- Multiple modes build a **nested folder path**, e.g. `Documents/2025/05/Office`.
- **Dry run** never moves files; shows preview (CLI table or GUI grid).
- **Real run** writes `DEST/sortinghat_logs/move_log_*.json` for undo.
- Name clashes get a timestamp suffix.

---

### Semantic classification

- Model: `all-MiniLM-L6-v2` (configurable in `defaults.json`).
- Labels: Work, Study, Personal, Finance, Project, Research, Resume.
- Cosine similarity vs label prototypes; low confidence → label skipped.
- Text from `.txt`, `.md`, `.docx`, `.pdf` only.

To try another small model, set in `config/defaults.json`:

```json
"semantic_model": "sentence-transformers/all-MiniLM-L12-v2"
```

---

### Android / cross-platform notes

SortingHat runs on **Windows and Linux** (and macOS for CLI/GUI). It does not run as an on-device Android app yet; it organizes **folders that contain mobile-style files** (`.apk`, `.aab`, `.obb`, `.3gp`, `.heic`, etc.) after you copy or sync them to your PC.

A future mobile app can call the same `sortinghat.organizer` module over a thin API layer.

---

### Build Windows executable (PyInstaller)

```powershell
pyinstaller --name SortingHat --onefile --noconsole ^
  --add-data "sortinghat/data;sortinghat/data" ^
  --add-data "config;config" ^
  main.py
```

Use `:` instead of `;` for `--add-data` on Linux.

---

### Troubleshooting

| Issue | Fix |
|-------|-----|
| `No module named sortinghat` | Run from repo root: `pip install -e .` |
| `cannot import name 'version' from 'packaging'` | Broken venv — see **Repair environment** below |
| `No module named 'typing_extensions'` | Same — run repair script |
| GUI won't start | `pip install -r requirements-gui.txt` |
| Model download fails | Pre-download on a machine with internet; HuggingFace cache in user home |
| Slow on huge trees | `--dry-run`, fewer modes, raise `--skip-semantic-mb` |

**Repair environment** (check first):

```powershell
python -m sortinghat doctor
```

If packages are broken and `pip` fails, free disk space on `D:` then run either:

```powershell
.\scripts\repair_venv.ps1
```

or (no pip required):

```powershell
.venv\Scripts\python.exe scripts\bootstrap_deps.py
```

Pin: `packaging>=24.0,<26` — version 26 in a partial install often misses `version.py`.

---

### License

Provided as-is. Review licenses of PySide6, PyTorch, sentence-transformers, etc. before redistribution.
