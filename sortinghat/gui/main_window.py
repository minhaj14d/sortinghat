from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from sortinghat.classifier import ClassificationResult
from sortinghat.organizer import (
    CancellationToken,
    OrganizeConfig,
    Organizer,
    find_latest_move_log,
    undo_last_operation,
)
from sortinghat.paths import config_path
from sortinghat.gui.workers.dedup_worker import DedupWorker
from sortinghat.dedup import build_file_entries, DedupReport, FileEntry
from sortinghat.scanner import scan_directory

logger = logging.getLogger(__name__)


class LogTextHandler(logging.Handler):
    def __init__(self, widget: QtWidgets.QPlainTextEdit) -> None:
        super().__init__()
        self.widget = widget

    def emit(self, record: logging.LogRecord) -> None:  # type: ignore[override]
        msg = self.format(record)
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
    finished_with_summary = QtCore.Signal(int, int, object)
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
        self._dest_root: Optional[Path] = None
        self._worker_thread: Optional[WorkerThread] = None
        self._cancellation = CancellationToken()

        self._init_ui()
        self._configure_logging()
        self._apply_dark_theme(True)

    def _init_ui(self) -> None:
        central = QtWidgets.QWidget(self)
        self.setCentralWidget(central)

        main_layout = QtWidgets.QVBoxLayout(central)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        main_layout.addWidget(splitter, 1)

        self.settings_panel = QtWidgets.QWidget()
        self._build_settings_panel(self.settings_panel)

        right_container = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right_container)

        self.tab_widget = QtWidgets.QTabWidget()
        right_layout.addWidget(self.tab_widget, 1)

        # Tab 1: Organization Preview
        self.preview_tab = QtWidgets.QWidget()
        preview_tab_layout = QtWidgets.QVBoxLayout(self.preview_tab)
        preview_tab_layout.setContentsMargins(0, 0, 0, 0)

        self.preview_model = PreviewTableModel()
        self.preview_table = QtWidgets.QTableView()
        self.preview_table.setModel(self.preview_model)
        self.preview_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.preview_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.preview_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        preview_tab_layout.addWidget(self.preview_table)

        self.tab_widget.addTab(self.preview_tab, "Organization Preview")

        # Tab 2: Duplicate Detector
        self.dedup_tab = QtWidgets.QWidget()
        dedup_layout = QtWidgets.QVBoxLayout(self.dedup_tab)

        top_dedup_layout = QtWidgets.QHBoxLayout()
        self.dedup_summary_label = QtWidgets.QLabel("No scan performed yet.")
        self.dedup_summary_label.setStyleSheet("font-weight: bold;")
        top_dedup_layout.addWidget(self.dedup_summary_label, 1)

        top_dedup_layout.addWidget(QtWidgets.QLabel("Keep Strategy:"))
        self.strategy_combo = QtWidgets.QComboBox()
        self.strategy_combo.addItems(["First File (Default)", "Newest File", "Largest File"])
        top_dedup_layout.addWidget(self.strategy_combo)

        self.export_button = QtWidgets.QPushButton("Export Report (JSON)")
        self.export_button.setEnabled(False)
        top_dedup_layout.addWidget(self.export_button)

        dedup_layout.addLayout(top_dedup_layout)

        self.dedup_table = QtWidgets.QTableWidget()
        self.dedup_table.setColumnCount(4)
        self.dedup_table.setHorizontalHeaderLabels(["Group ID", "File Path", "Size (MB)", "Status"])
        self.dedup_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        self.dedup_table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.dedup_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.dedup_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        dedup_layout.addWidget(self.dedup_table, 3)

        self.dedup_log = QtWidgets.QTextEdit()
        self.dedup_log.setReadOnly(True)
        self.dedup_log.setMaximumHeight(120)
        self.dedup_log.setPlaceholderText("Deduplication logs will appear here...")
        dedup_layout.addWidget(self.dedup_log, 1)

        self.tab_widget.addTab(self.dedup_tab, "Duplicate Detector")

        splitter.addWidget(self.settings_panel)
        splitter.addWidget(right_container)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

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
        self.dedup_button = QtWidgets.QPushButton("Detect Duplicates")
        self.dark_mode_checkbox = QtWidgets.QCheckBox("Dark mode")
        self.dark_mode_checkbox.setChecked(True)

        controls_layout.addWidget(self.start_button)
        controls_layout.addWidget(self.stop_button)
        controls_layout.addWidget(self.undo_button)
        controls_layout.addWidget(self.dedup_button)
        controls_layout.addWidget(self.dark_mode_checkbox)

        self.start_button.clicked.connect(self.start_organizing)
        self.stop_button.clicked.connect(self.stop_organizing)
        self.undo_button.clicked.connect(self.undo_last)
        self.dedup_button.clicked.connect(self.start_deduplication)
        self.dark_mode_checkbox.toggled.connect(self._apply_dark_theme)

        self.strategy_combo.currentIndexChanged.connect(self.on_strategy_changed)
        self.export_button.clicked.connect(self.export_dedup_report)

    def _build_settings_panel(self, panel: QtWidgets.QWidget) -> None:
        layout = QtWidgets.QFormLayout(panel)

        self.source_edit = QtWidgets.QLineEdit()
        self.source_browse = QtWidgets.QPushButton("Browse")
        src_layout = QtWidgets.QHBoxLayout()
        src_layout.addWidget(self.source_edit, 1)
        src_layout.addWidget(self.source_browse)
        layout.addRow("Source folder:", src_layout)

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
        self.mode_filetype.setChecked(True)
        self.mode_date = QtWidgets.QCheckBox("Organize by Date (Year/Month)")
        self.mode_app = QtWidgets.QCheckBox("Organize by App / Platform")
        self.mode_size = QtWidgets.QCheckBox("Organize by Size")
        self.mode_semantic = QtWidgets.QCheckBox("Organize by Semantic Topic (AI)")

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
        handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
        root_logger.addHandler(handler)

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

        if hasattr(self, "_dedup_worker") and self._dedup_worker and self._dedup_worker.isRunning():
            QtWidgets.QMessageBox.warning(
                self,
                "SortingHat",
                "A duplicate detection scan is running. Please wait for it to finish.",
            )
            return

        source = Path(self.source_edit.text()).expanduser()
        dest = Path(self.dest_edit.text()).expanduser()

        if not source.is_dir():
            QtWidgets.QMessageBox.warning(
                self, "SortingHat", "Please select a valid source folder."
            )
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
        self._dest_root = dest
        self.dedup_button.setEnabled(False)

        config = OrganizeConfig(
            source_dir=source,
            destination_root=dest,
            include_subdirectories=self.include_subdirs_checkbox.isChecked(),
            modes=modes,
            dry_run=self.dry_run_checkbox.isChecked(),
            skip_semantic_mb=self.skip_semantic_spin.value(),
            rules_path=config_path("rules.json"),
        )

        self._cancellation = CancellationToken()

        organizer = Organizer(
            config=config,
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
        percent = int(current * 100 / total) if total > 0 else 0
        self.progress_bar.setValue(percent)

    @QtCore.Slot(int, int, object)
    def _on_finished(
        self,
        files_processed: int,
        files_moved: int,
        move_log_path: Optional[Path],
    ) -> None:
        self.dedup_button.setEnabled(True)
        self._move_log_path = move_log_path
        if not self._move_log_path and self._dest_root:
            self._move_log_path = find_latest_move_log(self._dest_root)

        msg = f"Processed {files_processed} files."
        if move_log_path:
            msg += f" Moved {files_moved} files. Log: {move_log_path}"
        else:
            msg += " (Dry run or no moves performed.)"
        logger.info(msg)
        QtWidgets.QMessageBox.information(self, "SortingHat", msg)

    @QtCore.Slot(str)
    def _on_error(self, message: str) -> None:
        self.dedup_button.setEnabled(True)
        QtWidgets.QMessageBox.critical(self, "SortingHat", f"Error: {message}")

    def stop_organizing(self) -> None:
        if self._worker_thread is None or not self._worker_thread.isRunning():
            return
        self._cancellation.cancel()
        logger.info("Cancellation requested. Waiting for worker to stop...")

    def undo_last(self) -> None:
        if not self._dest_root:
            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                "Select a destination folder first.",
            )
            return

        history_file = self._dest_root / ".sortinghat" / "history.json"
        if history_file.is_file():
            try:
                from sortinghat.history import execute_undo, preview_undo

                preview = preview_undo(self._dest_root, None)
                if preview["restore_count"] == 0:
                    QtWidgets.QMessageBox.information(
                        self,
                        "SortingHat",
                        "No undoable transaction found.",
                    )
                    return
                confirm = QtWidgets.QMessageBox.question(
                    self,
                    "SortingHat",
                    f"Restore {preview['restore_count']} file(s) from run {preview['run_id']}?",
                )
                if confirm != QtWidgets.QMessageBox.Yes:
                    return
                result = execute_undo(self._dest_root, preview["run_id"])
                QtWidgets.QMessageBox.information(
                    self,
                    "SortingHat",
                    f"Restored {result['restored']} files (run_id={result['run_id']}).",
                )
                return
            except Exception as exc:  # noqa: BLE001
                QtWidgets.QMessageBox.critical(self, "SortingHat", f"Undo failed: {exc}")
                return

        log_path = self._move_log_path or find_latest_move_log(self._dest_root)
        if not log_path:
            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                "No move log is available for undo. Run a non-dry operation first.",
            )
            return
        try:
            restored = undo_last_operation(log_path)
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

    def start_deduplication(self) -> None:
        if hasattr(self, "_dedup_worker") and self._dedup_worker and self._dedup_worker.isRunning():
            QtWidgets.QMessageBox.warning(
                self,
                "SortingHat",
                "A duplicate detection scan is already running.",
            )
            return

        if self._worker_thread is not None and self._worker_thread.isRunning():
            QtWidgets.QMessageBox.warning(
                self,
                "SortingHat",
                "An organization task is running. Please stop or wait for it to finish.",
            )
            return

        source = Path(self.source_edit.text()).expanduser()
        if not source.is_dir():
            QtWidgets.QMessageBox.warning(
                self, "SortingHat", "Please select a valid source folder."
            )
            return

        self.dedup_button.setEnabled(False)
        self.start_button.setEnabled(False)
        self.undo_button.setEnabled(False)
        self.strategy_combo.setEnabled(False)
        self.export_button.setEnabled(False)

        self.dedup_log.clear()
        self.dedup_table.setRowCount(0)
        self.dedup_summary_label.setText("Scanning duplicates...")

        import time
        self._dedup_start_time = time.time()
        self.dedup_log.append("Dedup scan started")

        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            if self.preview_model.rowCount() > 0:
                files_metadata = [row.file for row in self.preview_model._rows]
                paths = [f.path for f in files_metadata]
                self.dedup_log.append(f"Using {len(paths)} files from current preview model.")
            else:
                self.dedup_log.append(f"Scanning directory: {source}")
                files_metadata = scan_directory(
                    source,
                    include_subdirectories=self.include_subdirs_checkbox.isChecked(),
                )
                paths = [f.path for f in files_metadata]
                self.dedup_log.append(f"Discovered {len(paths)} files in source directory.")

            file_entries = build_file_entries(paths)
        except Exception as exc:
            self.dedup_log.append(f"Error during file scanning: {exc}")
            self.dedup_button.setEnabled(True)
            self.start_button.setEnabled(True)
            self.undo_button.setEnabled(True)
            self.strategy_combo.setEnabled(True)
            QtWidgets.QApplication.restoreOverrideCursor()
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

        self._dedup_worker = DedupWorker(file_entries, self)
        self._dedup_worker.progress.connect(self.on_dedup_progress)
        self._dedup_worker.finished.connect(self.on_dedup_finished)
        self._dedup_worker.start()

    @QtCore.Slot(str)
    def on_dedup_progress(self, msg: str) -> None:
        self.dedup_log.append(msg)
        logger.info(msg)

    @QtCore.Slot(object)
    def on_dedup_finished(self, report: DedupReport) -> None:
        self.show_dedup_results(report)

        total_groups = len(report.groups)
        wasted_mb = report.wasted_space() / (1024 * 1024)

        import time
        duration = time.time() - self._dedup_start_time
        log_msgs = [
            f"Found {total_groups} duplicate groups",
            f"Wasted space: {wasted_mb:.2f} MB",
            f"Completed in {duration:.2f} seconds"
        ]
        for msg in log_msgs:
            self.dedup_log.append(msg)
            logger.info(msg)

        self.dedup_button.setEnabled(True)
        self.start_button.setEnabled(True)
        self.undo_button.setEnabled(True)
        self.strategy_combo.setEnabled(True)

        self.tab_widget.setCurrentIndex(1)

    def show_dedup_results(self, report: DedupReport) -> None:
        self.dedup_table.clearContents()
        self.dedup_table.setRowCount(0)

        total_groups = len(report.groups)
        wasted_mb = report.wasted_space() / (1024 * 1024)

        self.dedup_summary_label.setText(
            f"Total duplicate groups: {total_groups} | Wasted space: {wasted_mb:.2f} MB"
        )

        self.export_button.setEnabled(total_groups > 0)
        self._current_dedup_report = report

        strategy = self.strategy_combo.currentIndex()

        row_idx = 0
        for group in report.groups:
            keep_file = self._select_keep_file(group.files, strategy)

            for file_entry in group.files:
                self.dedup_table.insertRow(row_idx)

                # Group ID
                group_item = QtWidgets.QTableWidgetItem(group.hash[:8] if len(group.hash) > 8 else group.hash)
                group_item.setTextAlignment(QtCore.Qt.AlignCenter)
                self.dedup_table.setItem(row_idx, 0, group_item)

                # File Path
                path_item = QtWidgets.QTableWidgetItem(str(file_entry.path))
                self.dedup_table.setItem(row_idx, 1, path_item)

                # Size (MB)
                size_mb = file_entry.size / (1024 * 1024)
                size_item = QtWidgets.QTableWidgetItem(f"{size_mb:.2f}")
                size_item.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                self.dedup_table.setItem(row_idx, 2, size_item)

                # Status
                is_keep = (file_entry.path == keep_file.path)
                status_str = "KEEP" if is_keep else "DUPLICATE"
                status_item = QtWidgets.QTableWidgetItem(status_str)
                status_item.setTextAlignment(QtCore.Qt.AlignCenter)

                if is_keep:
                    keep_brush = QtGui.QBrush(QtGui.QColor(46, 125, 50, 60))
                    status_item.setBackground(keep_brush)
                    status_item.setForeground(QtGui.QBrush(QtCore.Qt.green))
                    font = status_item.font()
                    font.setBold(True)
                    status_item.setFont(font)

                    group_item.setBackground(keep_brush)
                    path_item.setBackground(keep_brush)
                    size_item.setBackground(keep_brush)
                else:
                    dup_brush = QtGui.QBrush(QtGui.QColor(198, 40, 40, 20))
                    status_item.setBackground(dup_brush)
                    status_item.setForeground(QtGui.QBrush(QtGui.QColor(239, 154, 154)))

                self.dedup_table.setItem(row_idx, 3, status_item)
                row_idx += 1

    def _select_keep_file(self, files: List[FileEntry], strategy: int) -> FileEntry:
        if not files:
            raise ValueError("Empty file list")

        if strategy == 0:
            return files[0]
        elif strategy == 1:
            try:
                return max(files, key=lambda f: f.path.stat().st_mtime if f.path.exists() else 0)
            except Exception:
                return files[0]
        elif strategy == 2:
            return max(files, key=lambda f: f.size)
        return files[0]

    def on_strategy_changed(self) -> None:
        if hasattr(self, "_current_dedup_report") and self._current_dedup_report:
            self.show_dedup_results(self._current_dedup_report)

    def export_dedup_report(self) -> None:
        if not hasattr(self, "_current_dedup_report") or not self._current_dedup_report:
            return

        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "Save Duplicate Report",
            str(Path.home() / "duplicate_report.json"),
            "JSON Files (*.json)"
        )
        if not path:
            return

        try:
            import json
            report_dict = {
                "total_groups": len(self._current_dedup_report.groups),
                "total_duplicates": self._current_dedup_report.total_duplicates(),
                "wasted_bytes": self._current_dedup_report.wasted_space(),
                "wasted_mb": f"{self._current_dedup_report.wasted_space() / (1024 * 1024):.2f}",
                "groups": []
            }

            strategy = self.strategy_combo.currentIndex()
            for group in self._current_dedup_report.groups:
                keep = self._select_keep_file(group.files, strategy)
                group_data = {
                    "hash": group.hash,
                    "total_size": group.total_size(),
                    "recommended_keep": str(keep.path),
                    "files": [
                        {
                            "path": str(f.path),
                            "size": f.size,
                            "is_keep": f.path == keep.path
                        }
                        for f in group.files
                    ]
                }
                report_dict["groups"].append(group_data)

            with open(path, "w", encoding="utf-8") as f:
                json.dump(report_dict, f, indent=2)

            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                f"Report successfully saved to {path}"
            )
        except Exception as exc:
            QtWidgets.QMessageBox.critical(
                self,
                "SortingHat",
                f"Failed to export report: {exc}"
            )
