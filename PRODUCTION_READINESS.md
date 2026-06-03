# SortingHat Production Readiness — v0.3.0

## 1. Updated architecture diagram

```mermaid
flowchart TB
    subgraph core [Core — no ML]
        S[scanner.py] --> M[FileMetadata + optional metadata]
        M --> C[classifier.py]
        C --> O[organizer.py]
        O --> MV[moves.py safe_move]
        O --> H[history.py transactions]
        D[dedupe.py] --> S
        A[analytics.py] --> S
    end

    subgraph optional [Optional extras]
        MD[metadata.py EXIF/ID3] --> M
        TE[text_extraction.py] --> SEM[semantic.py MiniLM]
        SEM --> C
    end

    CLI[cli/commands.py] --> O
    CLI --> D
    CLI --> A
    CLI --> H
    GUI[gui/main_window.py] --> O
```

**Pipeline unchanged:** `scan → classify → organize`. New modules attach at scan (metadata), side commands (duplicates, analyze), and post-move (history).

---

## 2. Feature completion checklist

| Feature | Before (v0.2) | After (v0.3) |
|---------|---------------|--------------|
| Duplicate detection | ❌ | ✅ BLAKE3, size→partial→full, JSON report |
| Multi-run undo | Single move log only | ✅ `.sortinghat/history.json`, run_id, preview |
| EXIF / ID3 metadata | ❌ | ✅ Optional `[media]`, `effective_date` for sort |
| PDF extraction | PyPDF2 | ✅ pypdf via `[ai]` |
| Storage analytics | ❌ | ✅ `sortinghat analyze` |
| Configurable semantic labels | 7 hardcoded | ✅ `defaults.json` + per-label thresholds |
| Semantic default | Opt-in CLI | ✅ Still opt-in (`-m semantic`) |
| Core without ML | ❌ torch required | ✅ `pip install -e .` only |
| Tests | ❌ | ✅ 18 pytest cases |
| CI | ❌ | ✅ GitHub Actions Ubuntu + Windows |
| Structured logging | Ad-hoc | ✅ JSON logs via `--json-log`, run_id |
| Error categories | Silent catches | ✅ `errors.py` recoverable/fatal |
| Cross-volume moves | shutil.move only | ✅ copy+verify fallback |
| License | Proprietary in pyproject | ✅ MIT |
| CONTRIBUTING.md | ❌ | ✅ |

---

## 3. Dependency breakdown

| Extra | Packages | Used for |
|-------|----------|----------|
| **core** | blake3, packaging, typing-extensions | scan, organize, dedupe, analyze, undo |
| **[ai]** | torch, transformers, sentence-transformers, numpy, pypdf, python-docx | `-m semantic` |
| **[media]** | Pillow, mutagen | `--enrich-media`, EXIF date, ID3 tags |
| **[ocr]** | pytesseract | Reserved stub for future OCR |
| **[gui]** | PySide6 | Desktop app |
| **[dev]** | pytest, pytest-cov, ruff | CI / local dev |

Install examples:

```bash
pip install -e .                 # ~5 MB core
pip install -e ".[ai,media,gui]" # full feature set
```

---

## 4. Performance impact estimate

| Operation | 10k files | 100k files | Notes |
|-----------|-----------|------------|-------|
| Scan only | <2 s | 10–30 s | I/O bound, 4 workers |
| Organize (file_type) | <3 s + moves | Same scan | Moves dominate on HDD |
| Duplicate detection | ~5–15 s | 1–3 min | Hash only size-colliding files |
| Analyze + dupes | Similar to dupes | Dupes skipped >50k in analyze | Run `duplicates` separately |
| Semantic batch | +2–5 min / 5k docs | N/A at scale | Only eligible text files |

Memory: streaming BLAKE3 keeps RAM flat for 5 GB+ files (1 MB read chunks). Semantic peak ~400–600 MB when `[ai]` loaded.

---

## 5. Safety guarantees

| Risk | Mitigation |
|------|------------|
| Accidental moves | Dry-run recommended; GUI defaults to dry-run |
| Partial failure | Move errors logged; recoverable errors don't crash whole run |
| Cross-disk move data loss | `safe_move` copies, verifies size, then deletes source |
| Name clashes | Timestamp suffix on conflict |
| Undo wrong run | `--preview` shows planned restores; `--run-id` targets specific transaction |
| Undo after restart | History persisted in `DEST/.sortinghat/history.json` |
| Duplicate deletion | **Never** — report-only pipeline |
| ML install burden | Core works without torch; semantic fails fast with `doctor` hint |
| History corruption | Atomic write via `.tmp` replace |

**What we do not guarantee:** undo after manual edits outside SortingHat, or if destination files were deleted before undo.

---

## New commands summary

```bash
sortinghat duplicates PATH [--json] [--output report.json]
sortinghat analyze PATH [--json] [--skip-duplicates]
sortinghat history --dest PATH [--all] [--json]
sortinghat undo --dest PATH [--run-id ID] [--preview] [--json]
sortinghat organize ... --enrich-media   # requires [media]
sortinghat ... --json-log                # structured stderr logs
```

---

## Immediate contributor onboarding (<10 min)

1. `pip install -e ".[dev]"`  
2. `pytest` — all tests use temp dirs  
3. Read `sortinghat/organizer.py` — single orchestration entry  
4. Read `CONTRIBUTING.md` — principles and PR expectations  
