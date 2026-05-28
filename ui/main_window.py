from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from core.classifier import ClassificationResult
from core.organizer import (
    CancellationToken,
    OrganizeConfig,
    Organizer,
    undo_last_operation,
)

logger = logging.getLogger(__name__)


class LogTextHandler(logging.Handler):
    """Logging handler that writes messages into a QPlainTextEdit."""

    def __init__(self, widget: QtWidgets.QPlainTextEdit) -> None:
        super().__init__()
        self.widget = widget

    def emit(self, record: logging.LogRecord) -> None:  # type: ignore[override]
        msg = self.format(record)
        # Ensure UI updates occur in the main thread
        QtCore.QMetaObject.invokeMethod(
            self.widget,
            "appendPlainText",
            QtCore.Qt.QueuedConnection,
            QtCore.Q_ARG(str, msg),
        )


class PreviewTableModel(QtCore.QAbstractTableModel):
    headers = ["File Name", "Original Path", "Detected Tags", "Target Folder"]

    def __init__(self) -> None:
        super().__init__()
        self._rows: List[ClassificationResult] = []

    def rowCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:  # type: ignore[override]
        return len(self._rows)

    def columnCount(self, parent: QtCore.QModelIndex = QtCore.QModelIndex()) -> int:  # type: ignore[override]
        return len(self.headers)

    def data(
        self,
        index: QtCore.QModelIndex,
        role: int = QtCore.Qt.DisplayRole,
    ):  # type: ignore[override]
        if not index.isValid() or role not in (QtCore.Qt.DisplayRole, QtCore.Qt.ToolTipRole):
            return None

        row = self._rows[index.row()]
        col = index.column()

        if col == 0:
            return row.file.path.name
        if col == 1:
            return str(row.file.path)
        if col == 2:
            return ", ".join(row.tags)
        if col == 3:
            return row.target_subfolder
        return None

    def headerData(
        self,
        section: int,
        orientation: QtCore.Qt.Orientation,
        role: int = QtCore.Qt.DisplayRole,
    ):  # type: ignore[override]
        if orientation == QtCore.Qt.Horizontal and role == QtCore.Qt.DisplayRole:
            return self.headers[section]
        return super().headerData(section, orientation, role)

    def clear(self) -> None:
        self.beginResetModel()
        self._rows.clear()
        self.endResetModel()

    def add_row(self, result: ClassificationResult) -> None:
        row_idx = len(self._rows)
        self.beginInsertRows(QtCore.QModelIndex(), row_idx, row_idx)
        self._rows.append(result)
        self.endInsertRows()


class WorkerThread(QtCore.QThread):
    progress = QtCore.Signal(int, int, ClassificationResult)
    finished_with_summary = QtCore.Signal(int, int, object)  # files_processed, files_moved, move_log_path
    error = QtCore.Signal(str)

    def __init__(self, organizer: Organizer, parent: Optional[QtCore.QObject] = None) -> None:
        super().__init__(parent)
        self.organizer = organizer

    def run(self) -> None:  # type: ignore[override]
        try:
            summary = self.organizer.run()
            self.finished_with_summary.emit(
                summary.files_processed,
                summary.files_moved,
                summary.move_log_path,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Organizer failed: %s", exc)
            self.error.emit(str(exc))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, app_base_dir: Path) -> None:
        super().__init__()
        self.app_base_dir = app_base_dir
        self.setWindowTitle("SortingHat - Local AI File Organizer")
        self.resize(1200, 700)

        self._move_log_path: Optional[Path] = None
        self._worker_thread: Optional[WorkerThread] = None
        self._cancellation = CancellationToken()

        self._init_ui()
        self._configure_logging()
        self._apply_dark_theme(True)

    # UI setup -------------------------------------------------------------
    def _init_ui(self) -> None:
        central = QtWidgets.QWidget(self)
        self.setCentralWidget(central)

        main_layout = QtWidgets.QVBoxLayout(central)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        main_layout.addWidget(splitter, 1)

        # Left: settings panel
        self.settings_panel = QtWidgets.QWidget()
        self._build_settings_panel(self.settings_panel)

        # Right: preview table
        right_container = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right_container)
        self.preview_model = PreviewTableModel()
        self.preview_table = QtWidgets.QTableView()
        self.preview_table.setModel(self.preview_model)
        self.preview_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.preview_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.preview_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        right_layout.addWidget(self.preview_table, 1)

        splitter.addWidget(self.settings_panel)
        splitter.addWidget(right_container)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        # Bottom: logs + controls
        bottom_layout = QtWidgets.QVBoxLayout()
        main_layout.addLayout(bottom_layout)

        self.log_console = QtWidgets.QPlainTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumHeight(180)
        bottom_layout.addWidget(self.log_console)

        controls_layout = QtWidgets.QHBoxLayout()
        bottom_layout.addLayout(controls_layout)

        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setTextVisible(True)
        controls_layout.addWidget(self.progress_bar, 1)

        self.start_button = QtWidgets.QPushButton("Start")
        self.stop_button = QtWidgets.QPushButton("Stop")
        self.undo_button = QtWidgets.QPushButton("Undo Last")
        self.dark_mode_checkbox = QtWidgets.QCheckBox("Dark mode")
        self.dark_mode_checkbox.setChecked(True)

        controls_layout.addWidget(self.start_button)
        controls_layout.addWidget(self.stop_button)
        controls_layout.addWidget(self.undo_button)
        controls_layout.addWidget(self.dark_mode_checkbox)

        # Wire signals
        self.start_button.clicked.connect(self.start_organizing)
        self.stop_button.clicked.connect(self.stop_organizing)
        self.undo_button.clicked.connect(self.undo_last)
        self.dark_mode_checkbox.toggled.connect(self._apply_dark_theme)

    def _build_settings_panel(self, panel: QtWidgets.QWidget) -> None:
        layout = QtWidgets.QFormLayout(panel)

        # Source directory
        self.source_edit = QtWidgets.QLineEdit()
        self.source_browse = QtWidgets.QPushButton("Browse")
        src_layout = QtWidgets.QHBoxLayout()
        src_layout.addWidget(self.source_edit, 1)
        src_layout.addWidget(self.source_browse)
        layout.addRow("Source folder:", src_layout)

        # Destination directory
        self.dest_edit = QtWidgets.QLineEdit()
        self.dest_browse = QtWidgets.QPushButton("Browse")
        dest_layout = QtWidgets.QHBoxLayout()
        dest_layout.addWidget(self.dest_edit, 1)
        dest_layout.addWidget(self.dest_browse)
        layout.addRow("Destination root:", dest_layout)

        self.include_subdirs_checkbox = QtWidgets.QCheckBox("Include subdirectories")
        self.include_subdirs_checkbox.setChecked(True)
        layout.addRow(self.include_subdirs_checkbox)

        layout.addRow(QtWidgets.QLabel("Organization modes:"))

        self.mode_filetype = QtWidgets.QCheckBox("Organize by File Type")
        self.mode_date = QtWidgets.QCheckBox("Organize by Date (Year/Month)")
        self.mode_app = QtWidgets.QCheckBox("Organize by App")
        self.mode_size = QtWidgets.QCheckBox("Organize by Size")
        self.mode_semantic = QtWidgets.QCheckBox("Organize by Semantic Topic (LLM)")

        for cb in [
            self.mode_filetype,
            self.mode_date,
            self.mode_app,
            self.mode_size,
            self.mode_semantic,
        ]:
            layout.addRow(cb)

        self.dry_run_checkbox = QtWidgets.QCheckBox("Dry run (preview only)")
        self.dry_run_checkbox.setChecked(True)
        layout.addRow(self.dry_run_checkbox)

        self.skip_semantic_spin = QtWidgets.QSpinBox()
        self.skip_semantic_spin.setRange(1, 2048)
        self.skip_semantic_spin.setValue(25)
        self.skip_semantic_spin.setSuffix(" MB")
        layout.addRow("Skip semantic for files larger than:", self.skip_semantic_spin)

        # Signal wiring for browse buttons
        self.source_browse.clicked.connect(lambda: self._select_folder(self.source_edit))
        self.dest_browse.clicked.connect(lambda: self._select_folder(self.dest_edit))

        layout.addItem(
            QtWidgets.QSpacerItem(
                10,
                10,
                QtWidgets.QSizePolicy.Minimum,
                QtWidgets.QSizePolicy.Expanding,
            )
        )

    def _configure_logging(self) -> None:
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        handler = LogTextHandler(self.log_console)
        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)

    # Theme ----------------------------------------------------------------
    def _apply_dark_theme(self, enabled: bool) -> None:
        app = QtWidgets.QApplication.instance()
        if app is None:
            return
        if not enabled:
            app.setStyleSheet("")
            app.setPalette(app.style().standardPalette())
            return

        dark_palette = QtGui.QPalette()
        dark_palette.setColor(QtGui.QPalette.Window, QtGui.QColor(53, 53, 53))
        dark_palette.setColor(QtGui.QPalette.WindowText, QtCore.Qt.white)
        dark_palette.setColor(QtGui.QPalette.Base, QtGui.QColor(35, 35, 35))
        dark_palette.setColor(QtGui.QPalette.AlternateBase, QtGui.QColor(53, 53, 53))
        dark_palette.setColor(QtGui.QPalette.ToolTipBase, QtCore.Qt.white)
        dark_palette.setColor(QtGui.QPalette.ToolTipText, QtCore.Qt.white)
        dark_palette.setColor(QtGui.QPalette.Text, QtCore.Qt.white)
        dark_palette.setColor(QtGui.QPalette.Button, QtGui.QColor(53, 53, 53))
        dark_palette.setColor(QtGui.QPalette.ButtonText, QtCore.Qt.white)
        dark_palette.setColor(QtGui.QPalette.BrightText, QtCore.Qt.red)
        dark_palette.setColor(QtGui.QPalette.Link, QtGui.QColor(42, 130, 218))
        dark_palette.setColor(QtGui.QPalette.Highlight, QtGui.QColor(42, 130, 218))
        dark_palette.setColor(QtGui.QPalette.HighlightedText, QtCore.Qt.black)

        app.setPalette(dark_palette)

    # Actions --------------------------------------------------------------
    def _select_folder(self, line_edit: QtWidgets.QLineEdit) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            "Select folder",
            str(Path.home()),
        )
        if path:
            line_edit.setText(path)

    def _collect_modes(self) -> list[str]:
        modes: list[str] = []
        if self.mode_filetype.isChecked():
            modes.append("file_type")
        if self.mode_date.isChecked():
            modes.append("date")
        if self.mode_app.isChecked():
            modes.append("app")
        if self.mode_size.isChecked():
            modes.append("size")
        if self.mode_semantic.isChecked():
            modes.append("semantic")
        return modes

    def start_organizing(self) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            QtWidgets.QMessageBox.warning(
                self,
                "SortingHat",
                "An organization task is already running.",
            )
            return

        source = Path(self.source_edit.text()).expanduser()
        dest = Path(self.dest_edit.text()).expanduser()

        if not source.is_dir():
            QtWidgets.QMessageBox.warning(self, "SortingHat", "Please select a valid source folder.")
            return
        if not dest:
            QtWidgets.QMessageBox.warning(
                self,
                "SortingHat",
                "Please select a destination root folder.",
            )
            return

        modes = self._collect_modes()
        if not modes:
            QtWidgets.QMessageBox.warning(
                self,
                "SortingHat",
                "Please select at least one organization mode.",
            )
            return

        self.preview_model.clear()
        self.progress_bar.setValue(0)

        config = OrganizeConfig(
            source_dir=source,
            destination_root=dest,
            include_subdirectories=self.include_subdirs_checkbox.isChecked(),
            modes=modes,
            dry_run=self.dry_run_checkbox.isChecked(),
            skip_semantic_mb=self.skip_semantic_spin.value(),
        )

        rules_path = self.app_base_dir / "config" / "rules.json"

        # New cancellation token for this run
        self._cancellation = CancellationToken()

        organizer = Organizer(
            config=config,
            rules_path=rules_path,
            cancellation_token=self._cancellation,
            progress_callback=self._on_progress_from_worker,
            log_callback=lambda msg: logger.info(msg),
        )

        self._worker_thread = WorkerThread(organizer, self)
        self._worker_thread.progress.connect(self._on_progress)
        self._worker_thread.finished_with_summary.connect(self._on_finished)
        self._worker_thread.error.connect(self._on_error)
        self._worker_thread.start()

    @QtCore.Slot(int, int, ClassificationResult)
    def _on_progress(self, current: int, total: int, result: ClassificationResult) -> None:
        self._on_progress_from_worker(current, total, result)

    def _on_progress_from_worker(
        self,
        current: int,
        total: int,
        result: ClassificationResult,
    ) -> None:
        self.preview_model.add_row(result)
        if total > 0:
            percent = int(current * 100 / total)
        else:
            percent = 0
        self.progress_bar.setValue(percent)

    @QtCore.Slot(int, int, object)
    def _on_finished(
        self,
        files_processed: int,
        files_moved: int,
        move_log_path: Optional[Path],
    ) -> None:
        self._move_log_path = move_log_path
        msg = f"Processed {files_processed} files."
        if move_log_path:
            msg += f" Moved {files_moved} files. Log: {move_log_path}"
        else:
            msg += " (Dry run or no moves performed.)"
        logger.info(msg)
        QtWidgets.QMessageBox.information(self, "SortingHat", msg)

    @QtCore.Slot(str)
    def _on_error(self, message: str) -> None:
        QtWidgets.QMessageBox.critical(self, "SortingHat", f"Error: {message}")

    def stop_organizing(self) -> None:
        if self._worker_thread is None or not self._worker_thread.isRunning():
            return
        self._cancellation.cancel()
        logger.info("Cancellation requested. Waiting for worker to stop...")

    def undo_last(self) -> None:
        if not self._move_log_path:
            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                "No move log is available for undo. Run a non-dry operation first.",
            )
            return
        try:
            restored = undo_last_operation(self._move_log_path)
            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                f"Restored {restored} files based on last move log.",
            )
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.critical(
                self,
                "SortingHat",
                f"Failed to undo last operation: {exc}",
            )

