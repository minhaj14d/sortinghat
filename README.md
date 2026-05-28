## SortingHat - Local AI File Organizer

SortingHat is a **fully local, offline-capable Windows desktop application** that helps you organize files in a selected directory using:

- **Rule-based classification** (extension, date, size, app)
- **Metadata-driven organization**
- **Offline semantic classification** using a small **sentence-transformer** model

The app is built with **Python 3.11+** and **PySide6**, runs on **CPU-only Windows machines**, and never calls any external APIs at runtime.

---

### 1. Features Overview

- **Directory selection**
  - Choose **source** folder
  - Choose **destination root** folder
  - Option to **include subdirectories**
- **Organization modes** (can enable multiple at once)
  - **By File Type** (using configurable `config/rules.json`)
  - **By Date** (Year / Month based on last modified time)
  - **By App** (e.g. Office, Browser, Developer)
  - **By Size** (Small / Medium / Large)
  - **By Semantic Topic** (Work, Study, Personal, Finance, Project, Research, Resume)
- **Semantic classification (offline)**
  - Uses `sentence-transformers/all-MiniLM-L6-v2` on CPU
  - Only analyzes text-readable files (`.txt`, `.md`, `.docx`, `.pdf`)
  - Skips files larger than a configurable size (MB)
- **Safety & usability**
  - **Dry run mode** (preview moves without touching files)
  - **Undo last operation** (log-based restore)
  - **Move log** saved as JSON (`sortinghat_logs/move_log_*.json`)
  - **Name conflict handling** (auto-rename with timestamp)
- **UI / UX**
  - Modern **PySide6** interface
  - **Left panel**: settings
  - **Right panel**: preview table
  - **Bottom**: logs console + progress bar + Start/Stop/Undo
  - **Dark mode support**

---

### 2. Project Structure

```text
sortinghat/
  main.py
  requirements.txt
  README.md
  config/
    rules.json
  core/
    scanner.py
    classifier.py
    organizer.py
    llm_engine.py
    text_extraction.py
  ui/
    main_window.py
```

---

### 3. Installation (Windows, Python 3.11+)

1. **Create and activate a virtual environment** (recommended):

```powershell
cd D:\Workflow\sortinghat
python -m venv .venv
.venv\Scripts\activate
```

2. **Install dependencies**:

```powershell
pip install --upgrade pip
pip install -r requirements.txt
```

The first run will download the small sentence-transformer model
(`all-MiniLM-L6-v2`) from HuggingFace. After that, it will be cached locally
and used completely offline.

---

### 4. Running the Application

From the project root:

```powershell
.venv\Scripts\activate
python main.py
```

This will launch the **SortingHat** desktop window.

---

### 5. Using the App

1. **Select Source folder**
   - Click **Browse** next to *Source folder* and choose the directory you want to organize.

2. **Select Destination root**
   - Click **Browse** next to *Destination root* and select where organized folders will be created.
   - SortingHat will **not** overwrite files; conflicts are resolved with timestamped names.

3. **Configure options**
   - **Include subdirectories**: whether to recursively scan subfolders.
   - **Organization modes**:
     - **Organize by File Type**: e.g. `Documents`, `Images`, `Videos`, etc.
     - **Organize by Date (Year/Month)**: creates nested folders like `2025/02`.
     - **Organize by App**: rough mapping to app categories (Office, Browser, Developer, etc.).
     - **Organize by Size**:
       - `< 10 MB` → Small
       - `10–100 MB` → Medium
       - `> 100 MB` → Large
     - **Organize by Semantic Topic (LLM)**:
       - Categories: **Work, Study, Personal, Finance, Project, Research, Resume**
       - Only runs on `.txt`, `.md`, `.docx`, `.pdf` and below the configured size threshold.
   - **Dry run (preview only)**:
     - When enabled, **no files are moved**; instead, a full preview appears in the table.
   - **Skip semantic for files larger than**:
     - Sets a maximum file size (in MB) for semantic analysis.

4. **Start organizing**
   - Click **Start**.
   - The preview table on the right fills with:
     - **File Name**
     - **Original Path**
     - **Detected Tags**
     - **Target Folder** (relative path under your destination root)
   - The **log console** at the bottom shows detailed progress.
   - The **progress bar** shows overall completion.

5. **Stop / cancel**
   - Click **Stop** to request cancellation; the current batch will finish safely.

6. **Undo last operation**
   - After a non-dry run, a **move log JSON** is saved under:
     - `DEST_ROOT\sortinghat_logs\move_log_YYYYMMDD_HHMMSS.json`
   - Click **Undo Last** to restore moved files based on the most recent log.

7. **Dark mode**
   - Use the **Dark mode** checkbox at the bottom-right to toggle the theme.

---

### 6. Editing Rule-Based Classification

The file `config/rules.json` defines which extensions map to which **file type**
categories. Example:

```json
{
  "version": 1,
  "categories": {
    "Documents": [".pdf", ".docx", ".txt", ".md", ".tex"],
    "Images": [".jpg", ".png", ".svg", ".webp", ".heic"],
    "Videos": [".mp4", ".mkv", ".3gp", ".webm", ".wmv"],
    "Audio": [".mp3", ".wav", ".aac", ".ogg"],
    "Code": [".py", ".js", ".html", ".css"],
    "Archives": [".zip", ".rar", ".7z"],
    "Executables": [".exe", ".msi", ".apk"]
  }
}
```

You can **add, remove, or change** extensions and categories as needed:

- Always use **lowercase** extensions including the leading dot, e.g. `.py`.
- Restart the app after editing the file to reload rules.

---

### 7. Semantic Classification Details

- Implementation uses:
  - `sentence-transformers/all-MiniLM-L6-v2` for embeddings.
  - **Cosine similarity** against learned label prototypes:
    - Work, Study, Personal, Finance, Project, Research, Resume.
- For each eligible file:
  - Text is extracted (up to a cap) using:
    - Plaintext reader for `.txt`, `.md`
    - `python-docx` for `.docx`
    - `PyPDF2` for `.pdf`
  - A semantic label is chosen with a confidence score.
  - If the **confidence is below a threshold**, the semantic label is omitted and
    only rule-based classification is used.

This approach is **small, fast, and CPU-friendly**, while still providing
useful semantic grouping for typical office and project documents.

---

### 8. Building a Windows Executable (PyInstaller)

To build a standalone **SortingHat.exe** for distribution:

1. Ensure you are in the virtual environment and dependencies are installed.

```powershell
cd D:\Workflow\sortinghat
.venv\Scripts\activate
pip install pyinstaller
```

2. Run PyInstaller:

```powershell
pyinstaller ^
  --name SortingHat ^
  --onefile ^
  --noconsole ^
  --add-data "config;config" ^
  main.py
```

Notes:

- The `--add-data "config;config"` flag ensures `rules.json` is bundled.
- On Windows, the data path separator inside `--add-data` is `;`.
- After the build completes, you will find `SortingHat.exe` in the `dist` folder.

3. Run the bundled executable:

```powershell
cd dist
.\SortingHat.exe
```

---

### 9. Troubleshooting

- **Blank window / crash at startup**
  - Ensure you are using **Python 3.11+**.
  - Reinstall dependencies: `pip install --force-reinstall -r requirements.txt`.

- **Model download issues**
  - The first semantic classification run downloads the model from HuggingFace.
  - If you need a fully offline environment, pre-download the model on a
    machine with internet and cache it in the HuggingFace cache directory
    (usually under your user home).

- **Performance tips**
  - For very large directories, start with **Dry run** and a subset of modes.
  - Increase or decrease the "skip semantic for files larger than" threshold
    based on your hardware.

---

### 10. License

This project is provided as-is for personal and internal use. Review and comply
with the licenses of third-party dependencies (PySide6, PyPDF2, python-docx,
torch, transformers, sentence-transformers, etc.) before redistribution.

