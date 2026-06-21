from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import List, Optional, Tuple

from PySide6 import QtCore, QtGui, QtWidgets

from sortinghat.classifier import ClassificationResult
from sortinghat.organizer import (
    CancellationToken,
    OrganizeConfig,
    Organizer,
    find_latest_move_log,
    undo_last_operation,
)
from sortinghat.paths import config_path, project_root
from sortinghat.gui.workers.dedup_worker import DedupWorker
from sortinghat.gui.workers.delete_worker import DeleteWorker
from sortinghat.gui.workers.rename_worker import RenameWorker
from sortinghat.dedup import build_file_entries, DedupReport, FileEntry
from sortinghat.scanner import scan_directory

logger = logging.getLogger(__name__)


def ensure_icon_exists() -> Path:
    """Generates the magic sorting hat placeholder icon if it is missing."""
    assets_dir = project_root() / "assets"
    icon_path = assets_dir / "icon.png"
    if icon_path.is_file():
        return icon_path

    assets_dir.mkdir(parents=True, exist_ok=True)

    # Programmatic vector-style magic hat generation
    img = QtGui.QImage(256, 256, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)

    painter = QtGui.QPainter(img)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)

    # Outer deep violet circular background
    grad = QtGui.QLinearGradient(0, 0, 256, 256)
    grad.setColorAt(0.0, QtGui.QColor(74, 20, 140))
    grad.setColorAt(1.0, QtGui.QColor(26, 35, 126))
    painter.setBrush(QtGui.QBrush(grad))
    painter.setPen(QtCore.Qt.NoPen)
    painter.drawEllipse(16, 16, 224, 224)

    # Stylized hat shape in gold
    hat_path = QtGui.QPainterPath()
    hat_path.moveTo(40, 180)
    hat_path.quadTo(128, 205, 216, 180)
    hat_path.quadTo(220, 175, 210, 170)
    hat_path.quadTo(128, 190, 46, 170)
    hat_path.quadTo(36, 175, 40, 180)

    hat_path.moveTo(70, 172)
    hat_path.cubicTo(100, 130, 90, 110, 120, 90)
    hat_path.cubicTo(130, 80, 110, 60, 140, 45)
    hat_path.quadTo(145, 48, 140, 52)
    hat_path.cubicTo(120, 75, 150, 100, 140, 125)
    hat_path.cubicTo(135, 140, 180, 155, 186, 172)

    hat_grad = QtGui.QLinearGradient(128, 45, 128, 190)
    hat_grad.setColorAt(0.0, QtGui.QColor(255, 215, 0))
    hat_grad.setColorAt(1.0, QtGui.QColor(255, 140, 0))

    painter.setBrush(QtGui.QBrush(hat_grad))
    painter.drawPath(hat_path)

    # Sparkle stars
    painter.setBrush(QtGui.QBrush(QtGui.QColor(255, 255, 255, 220)))

    def draw_star(cx, cy, r):
        star = QtGui.QPainterPath()
        star.moveTo(cx, cy - r)
        star.quadTo(cx, cy, cx + r, cy)
        star.quadTo(cx, cy, cx, cy + r)
        star.quadTo(cx, cy, cx - r, cy)
        star.quadTo(cx, cy, cx, cy - r)
        painter.drawPath(star)

    draw_star(75, 75, 10)
    draw_star(180, 85, 8)
    draw_star(145, 140, 6)
    draw_star(110, 60, 12)

    painter.end()
    img.save(str(icon_path))
    return icon_path


class HistoryPathComboBox(QtWidgets.QComboBox):
    """Editable folder path selector with drag-and-drop capability and history."""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.InsertAtTop)
        self.setAcceptDrops(True)
        self.lineEdit().setPlaceholderText("Drag and drop a folder here or browse...")

    def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(Path(url.toLocalFile()).is_dir() for url in urls):
                event.acceptProposedAction()

    def dropEvent(self, event: QtGui.QDropEvent) -> None:
        for url in event.mimeData().urls():
            path = Path(url.toLocalFile())
            if path.is_dir():
                self.setEditText(str(path))
                self._add_to_history(str(path))
                break

    def _add_to_history(self, path_str: str) -> None:
        items = [self.itemText(i) for i in range(self.count())]
        if path_str in items:
            self.removeItem(items.index(path_str))
        self.insertItem(0, path_str)
        self.setCurrentIndex(0)


class DuplicateGroupCard(QtWidgets.QFrame):
    """Collapsible card displaying a duplicate group with a keep-candidate selector."""

    def __init__(
        self,
        group_id: str,
        group: object,
        keep_file: FileEntry,
        select_keep_callback: callable,
        parent: Optional[QtWidgets.QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        self.setStyleSheet(
            "DuplicateGroupCard {"
            "  background-color: #2b2b2b;"
            "  border: 1px solid #3f3f3f;"
            "  border-radius: 8px;"
            "  margin: 4px;"
            "}"
        )

        layout = QtWidgets.QVBoxLayout(self)

        header_layout = QtWidgets.QHBoxLayout()

        self.toggle_btn = QtWidgets.QPushButton("▼")
        self.toggle_btn.setFixedWidth(30)
        self.toggle_btn.setStyleSheet(
            "font-weight: bold; background-color: transparent; border: none; color: #ffb300;"
        )
        header_layout.addWidget(self.toggle_btn)

        group_size_mb = group.total_size() / (1024 * 1024)
        wasted_size_mb = (group.total_size() - keep_file.size) / (1024 * 1024)

        self.title_label = QtWidgets.QLabel(
            f"<b>Group:</b> {group_id} | <b>Files:</b> {len(group.files)} | "
            f"<b>Total Size:</b> {group_size_mb:.2f} MB | <b>Reclaimable:</b> {wasted_size_mb:.2f} MB"
        )
        self.title_label.setStyleSheet("color: white; font-size: 13px;")
        header_layout.addWidget(self.title_label, 1)

        layout.addLayout(header_layout)

        self.files_container = QtWidgets.QWidget()
        files_layout = QtWidgets.QVBoxLayout(self.files_container)
        files_layout.setContentsMargins(10, 5, 10, 10)

        self.btn_group = QtWidgets.QButtonGroup(self)

        for idx, file_entry in enumerate(group.files):
            file_row = QtWidgets.QHBoxLayout()

            radio = QtWidgets.QRadioButton()
            if file_entry.path == keep_file.path:
                radio.setChecked(True)
            self.btn_group.addButton(radio, idx)
            file_row.addWidget(radio)

            path_lbl = QtWidgets.QLabel(str(file_entry.path))
            path_lbl.setWordWrap(True)
            if file_entry.path == keep_file.path:
                path_lbl.setStyleSheet("color: #4caf50; font-weight: bold;")
            else:
                path_lbl.setStyleSheet("color: #ef5350;")
            file_row.addWidget(path_lbl, 1)

            sz_mb = file_entry.size / (1024 * 1024)
            size_lbl = QtWidgets.QLabel(f"{sz_mb:.2f} MB")
            size_lbl.setStyleSheet("color: #888; font-family: monospace;")
            file_row.addWidget(size_lbl)

            files_layout.addLayout(file_row)

        layout.addWidget(self.files_container)

        self.toggle_btn.clicked.connect(self.toggle_expanded)
        self.btn_group.buttonClicked.connect(
            lambda btn: select_keep_callback(group, self.btn_group.id(btn))
        )

    def toggle_expanded(self) -> None:
        if self.files_container.isVisible():
            self.files_container.setVisible(False)
            self.toggle_btn.setText("►")
        else:
            self.files_container.setVisible(True)
            self.toggle_btn.setText("▼")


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
        self.main_window: Optional[MainWindow] = None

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
            if self.main_window and self.main_window.iso_rename_checkbox.isChecked():
                from sortinghat.rename_tools import suggest_iso_rename
                return suggest_iso_rename(row.file.path)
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
            self.organizer.progress_callback = self.progress.emit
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
        self.resize(1250, 750)

        icon_p = ensure_icon_exists()
        self.setWindowIcon(QtGui.QIcon(str(icon_p)))
        QtWidgets.QApplication.setWindowIcon(QtGui.QIcon(str(icon_p)))

        self._move_log_path: Optional[Path] = None
        self._dest_root: Optional[Path] = None
        self._worker_thread: Optional[WorkerThread] = None
        self._dedup_worker: Optional[DedupWorker] = None
        self._delete_worker: Optional[DeleteWorker] = None
        self._rename_worker: Optional[RenameWorker] = None
        self._cancellation = CancellationToken()
        self._manual_keep_selections = {}
        self._current_files: List[FileEntry] = []

        self._init_ui()
        self._configure_logging()
        self._apply_dark_theme(True)
        self.load_settings()

    def _init_ui(self) -> None:
        central = QtWidgets.QWidget(self)
        self.setCentralWidget(central)

        main_layout = QtWidgets.QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        main_splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        main_layout.addWidget(main_splitter, 1)

        # Left Navigation Sidebar
        self.sidebar = QtWidgets.QListWidget()
        self.sidebar.setIconSize(QtCore.QSize(24, 24))
        self.sidebar.setSpacing(4)
        self.sidebar.setStyleSheet(
            "QListWidget {"
            "  background-color: #202020;"
            "  border: none;"
            "  color: #d0d0d0;"
            "  font-size: 14px;"
            "  font-weight: bold;"
            "  padding-top: 15px;"
            "}"
            "QListWidget::item {"
            "  height: 45px;"
            "  padding-left: 15px;"
            "  border-radius: 4px;"
            "  margin: 2px 8px;"
            "}"
            "QListWidget::item:hover {"
            "  background-color: #2d2d2d;"
            "  color: white;"
            "}"
            "QListWidget::item:selected {"
            "  background-color: #ffb300;"
            "  color: black;"
            "}"
        )
        self.sidebar.addItem("🗂  Organizer")
        self.sidebar.addItem("🔍  Duplicate Manager")
        self.sidebar.addItem("✏  Rename Tools")
        self.sidebar.addItem("⚙  Settings")
        self.sidebar.addItem("ℹ  About")
        main_splitter.addWidget(self.sidebar)

        # Right Dynamic Panel (Stacked Widget)
        self.stacked_widget = QtWidgets.QStackedWidget()
        main_splitter.addWidget(self.stacked_widget)

        main_splitter.setStretchFactor(0, 1)
        main_splitter.setStretchFactor(1, 4)

        # Build Stacked Pages
        self._build_organizer_page()
        self._build_duplicate_page()
        self._build_rename_page()
        self._build_settings_page()
        self._build_about_page()

        self.sidebar.currentRowChanged.connect(self.stacked_widget.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

    def _build_organizer_page(self) -> None:
        self.organizer_page = QtWidgets.QWidget()
        self.stacked_widget.addWidget(self.organizer_page)

        org_layout = QtWidgets.QVBoxLayout(self.organizer_page)
        org_layout.setContentsMargins(15, 15, 15, 15)

        # Grid inputs
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(10)

        self.source_combo = HistoryPathComboBox()
        self.source_edit = self.source_combo.lineEdit()
        self.source_browse = QtWidgets.QPushButton("Browse")
        grid.addWidget(QtWidgets.QLabel("Source folder:"), 0, 0)
        grid.addWidget(self.source_combo, 0, 1)
        grid.addWidget(self.source_browse, 0, 2)

        self.dest_combo = HistoryPathComboBox()
        self.dest_edit = self.dest_combo.lineEdit()
        self.dest_browse = QtWidgets.QPushButton("Browse")
        grid.addWidget(QtWidgets.QLabel("Destination root:"), 1, 0)
        grid.addWidget(self.dest_combo, 1, 1)
        grid.addWidget(self.dest_browse, 1, 2)

        org_layout.addLayout(grid)

        # Options
        opts_layout = QtWidgets.QHBoxLayout()
        self.include_subdirs_checkbox = QtWidgets.QCheckBox("Include subdirectories")
        self.include_subdirs_checkbox.setChecked(True)
        opts_layout.addWidget(self.include_subdirs_checkbox)

        self.dry_run_checkbox = QtWidgets.QCheckBox("Smart Preview Mode (dry run)")
        self.dry_run_checkbox.setChecked(True)
        opts_layout.addWidget(self.dry_run_checkbox)

        self.iso_rename_checkbox = QtWidgets.QCheckBox("Enable ISO Rename Suggestions (Preview Only)")
        opts_layout.addWidget(self.iso_rename_checkbox)

        org_layout.addLayout(opts_layout)

        # Modes GroupBox
        modes_box = QtWidgets.QGroupBox("Organization Modes")
        modes_box_layout = QtWidgets.QHBoxLayout(modes_box)
        self.mode_filetype = QtWidgets.QCheckBox("File Type")
        self.mode_date = QtWidgets.QCheckBox("Date")
        self.mode_app = QtWidgets.QCheckBox("App")
        self.mode_size = QtWidgets.QCheckBox("Size")
        self.mode_semantic = QtWidgets.QCheckBox("Semantic (AI)")

        self.mode_filetype.setChecked(True)

        modes_box_layout.addWidget(self.mode_filetype)
        modes_box_layout.addWidget(self.mode_date)
        modes_box_layout.addWidget(self.mode_app)
        modes_box_layout.addWidget(self.mode_size)
        modes_box_layout.addWidget(self.mode_semantic)
        org_layout.addWidget(modes_box)

        # Semantic Threshold
        thresh_layout = QtWidgets.QHBoxLayout()
        self.skip_semantic_spin = QtWidgets.QSpinBox()
        self.skip_semantic_spin.setRange(1, 2048)
        self.skip_semantic_spin.setValue(25)
        self.skip_semantic_spin.setSuffix(" MB")
        thresh_layout.addWidget(QtWidgets.QLabel("Skip semantic for files larger than:"))
        thresh_layout.addWidget(self.skip_semantic_spin)
        thresh_layout.addStretch()
        org_layout.addLayout(thresh_layout)

        # Preview Table
        self.preview_model = PreviewTableModel()
        self.preview_model.main_window = self
        self.preview_table = QtWidgets.QTableView()
        self.preview_table.setModel(self.preview_model)
        self.preview_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.preview_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.preview_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        org_layout.addWidget(self.preview_table, 1)

        # Progress and Controls
        exec_layout = QtWidgets.QHBoxLayout()
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setTextVisible(True)
        exec_layout.addWidget(self.progress_bar, 1)

        self.start_button = QtWidgets.QPushButton("Start")
        self.stop_button = QtWidgets.QPushButton("Stop")
        self.undo_button = QtWidgets.QPushButton("Undo Last")

        exec_layout.addWidget(self.start_button)
        exec_layout.addWidget(self.stop_button)
        exec_layout.addWidget(self.undo_button)
        org_layout.addLayout(exec_layout)

        # Console Log
        self.log_console = QtWidgets.QPlainTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setMaximumHeight(100)
        org_layout.addWidget(self.log_console)

        # Connects
        self.source_browse.clicked.connect(lambda: self._select_folder(self.source_combo))
        self.dest_browse.clicked.connect(lambda: self._select_folder(self.dest_combo))
        self.start_button.clicked.connect(self.start_organizing)
        self.stop_button.clicked.connect(self.stop_organizing)
        self.undo_button.clicked.connect(self.undo_last)
        self.iso_rename_checkbox.toggled.connect(
            lambda: self.preview_model.layoutChanged.emit()
        )

    def _build_duplicate_page(self) -> None:
        self.duplicate_page = QtWidgets.QWidget()
        self.stacked_widget.addWidget(self.duplicate_page)

        dup_layout = QtWidgets.QVBoxLayout(self.duplicate_page)
        dup_layout.setContentsMargins(15, 15, 15, 15)

        # Dashboard frame
        dashboard = QtWidgets.QFrame()
        dashboard.setStyleSheet("QFrame { background-color: #2b2b2b; border-radius: 8px; padding: 12px; }")
        dash_grid = QtWidgets.QGridLayout(dashboard)

        self.dash_total_files_lbl = QtWidgets.QLabel("Total Duplicate Files: 0")
        self.dash_total_files_lbl.setStyleSheet("font-weight: bold; color: white; font-size: 13px;")
        self.dash_total_space_lbl = QtWidgets.QLabel("Reclaimable Storage: 0.00 MB")
        self.dash_total_space_lbl.setStyleSheet("font-weight: bold; color: white; font-size: 13px;")

        dash_grid.addWidget(self.dash_total_files_lbl, 0, 0)
        dash_grid.addWidget(self.dash_total_space_lbl, 0, 1)

        self.dash_space_bar = QtWidgets.QProgressBar()
        self.dash_space_bar.setTextVisible(True)
        self.dash_space_bar.setFormat("Reclaimable Space: %p%")
        dash_grid.addWidget(self.dash_space_bar, 1, 0, 1, 2)

        dup_layout.addWidget(dashboard)

        # Controls Row
        ctrls_layout = QtWidgets.QHBoxLayout()
        ctrls_layout.addWidget(QtWidgets.QLabel("Keep Strategy:"))
        self.strategy_combo = QtWidgets.QComboBox()
        self.strategy_combo.addItems(
            [
                "First File (Default)",
                "Newest File",
                "Largest File",
                "Path Priority (Downloads last)",
            ]
        )
        ctrls_layout.addWidget(self.strategy_combo)

        self.dedup_button = QtWidgets.QPushButton("Detect Duplicates")
        self.export_button = QtWidgets.QPushButton("Export JSON")
        self.export_button.setEnabled(False)
        self.delete_button = QtWidgets.QPushButton("Delete Duplicates")
        self.delete_button.setEnabled(False)
        self.delete_button.setStyleSheet(
            "background-color: #810000; color: white; font-weight: bold;"
        )

        ctrls_layout.addWidget(self.dedup_button)
        ctrls_layout.addWidget(self.export_button)
        ctrls_layout.addWidget(self.delete_button)
        dup_layout.addLayout(ctrls_layout)

        # Scroll Card Area
        self.scroll_area = QtWidgets.QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_content = QtWidgets.QWidget()
        self.scroll_layout = QtWidgets.QVBoxLayout(self.scroll_content)
        self.scroll_layout.setAlignment(QtCore.Qt.AlignTop)
        self.scroll_area.setWidget(self.scroll_content)

        dup_layout.addWidget(self.scroll_area, 1)

        # Log
        self.dedup_log = QtWidgets.QTextEdit()
        self.dedup_log.setReadOnly(True)
        self.dedup_log.setMaximumHeight(80)
        self.dedup_log.setPlaceholderText("Deduplication logs will appear here...")
        dup_layout.addWidget(self.dedup_log)

        # Connects
        self.dedup_button.clicked.connect(self.start_deduplication)
        self.strategy_combo.currentIndexChanged.connect(self.on_strategy_changed)
        self.export_button.clicked.connect(self.export_dedup_report)
        self.delete_button.clicked.connect(self.start_deletion)

    def _build_rename_page(self) -> None:
        self.rename_page = QtWidgets.QWidget()
        self.stacked_widget.addWidget(self.rename_page)

        rename_layout = QtWidgets.QVBoxLayout(self.rename_page)
        rename_layout.setContentsMargins(15, 15, 15, 15)

        # Inputs
        ren_grid = QtWidgets.QGridLayout()
        self.rename_combo = HistoryPathComboBox()
        self.rename_source_edit = self.rename_combo.lineEdit()
        self.rename_browse = QtWidgets.QPushButton("Browse")
        self.rename_scan_btn = QtWidgets.QPushButton("Scan & Suggest")

        ren_grid.addWidget(QtWidgets.QLabel("Target folder:"), 0, 0)
        ren_grid.addWidget(self.rename_combo, 0, 1)
        ren_grid.addWidget(self.rename_browse, 0, 2)
        ren_grid.addWidget(self.rename_scan_btn, 0, 3)

        rename_layout.addLayout(ren_grid)

        # Preview Table
        self.rename_table = QtWidgets.QTableWidget()
        self.rename_table.setColumnCount(4)
        self.rename_table.setHorizontalHeaderLabels(
            ["Select", "Original Name", "Suggested Name", "Diff Preview"]
        )
        self.rename_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Interactive
        )
        self.rename_table.horizontalHeader().setSectionResizeMode(
            3, QtWidgets.QHeaderView.Stretch
        )
        rename_layout.addWidget(self.rename_table, 1)

        # Execute
        ren_exec_layout = QtWidgets.QHBoxLayout()
        self.rename_exec_btn = QtWidgets.QPushButton("Rename Selected Files")
        self.rename_exec_btn.setEnabled(False)
        self.rename_exec_btn.setStyleSheet(
            "background-color: #ffb300; color: black; font-weight: bold; height: 30px;"
        )
        ren_exec_layout.addStretch()
        ren_exec_layout.addWidget(self.rename_exec_btn)
        rename_layout.addLayout(ren_exec_layout)

        # Log
        self.rename_log = QtWidgets.QTextEdit()
        self.rename_log.setReadOnly(True)
        self.rename_log.setMaximumHeight(80)
        self.rename_log.setPlaceholderText("Renaming status will appear here...")
        rename_layout.addWidget(self.rename_log)

        # Connects
        self.rename_browse.clicked.connect(self.browse_rename_folder)
        self.rename_scan_btn.clicked.connect(self.start_rename_scan)
        self.rename_exec_btn.clicked.connect(self.execute_rename)

    def _build_settings_page(self) -> None:
        self.settings_page = QtWidgets.QWidget()
        self.stacked_widget.addWidget(self.settings_page)

        sett_layout = QtWidgets.QVBoxLayout(self.settings_page)
        sett_layout.setContentsMargins(20, 20, 20, 20)

        sett_form = QtWidgets.QFormLayout()
        sett_form.setSpacing(12)

        self.settings_mode_filetype = QtWidgets.QCheckBox("Organize by File Type")
        self.settings_mode_date = QtWidgets.QCheckBox("Organize by Date (Year/Month)")
        self.settings_mode_app = QtWidgets.QCheckBox("Organize by App / Platform")
        self.settings_mode_size = QtWidgets.QCheckBox("Organize by Size")
        self.settings_mode_semantic = QtWidgets.QCheckBox("Organize by Semantic Topic (AI)")

        sett_form.addRow("Default organization modes:", self.settings_mode_filetype)
        sett_form.addRow("", self.settings_mode_date)
        sett_form.addRow("", self.settings_mode_app)
        sett_form.addRow("", self.settings_mode_size)
        sett_form.addRow("", self.settings_mode_semantic)

        self.settings_semantic_chk = QtWidgets.QCheckBox("Enable Semantic Topic classification")
        self.settings_dedup_chk = QtWidgets.QCheckBox("Enable Duplicate Manager tab in sidebar")
        self.settings_rename_chk = QtWidgets.QCheckBox("Enable ISO rename suggestions by default")

        sett_form.addRow("Toggles:", self.settings_semantic_chk)
        sett_form.addRow("", self.settings_dedup_chk)
        sett_form.addRow("", self.settings_rename_chk)

        self.settings_skip_spin = QtWidgets.QSpinBox()
        self.settings_skip_spin.setRange(1, 2048)
        self.settings_skip_spin.setSuffix(" MB")
        sett_form.addRow("Skip semantic for files larger than:", self.settings_skip_spin)

        sett_layout.addLayout(sett_form)

        self.save_settings_btn = QtWidgets.QPushButton("Save Settings")
        self.save_settings_btn.setStyleSheet(
            "background-color: #ffb300; color: black; font-weight: bold; height: 35px;"
        )
        sett_layout.addWidget(self.save_settings_btn)

        sett_layout.addStretch()

        self.save_settings_btn.clicked.connect(self.save_settings)

    def _build_about_page(self) -> None:
        self.about_page = QtWidgets.QWidget()
        self.stacked_widget.addWidget(self.about_page)

        about_layout = QtWidgets.QVBoxLayout(self.about_page)
        about_layout.setAlignment(QtCore.Qt.AlignCenter)

        card = QtWidgets.QFrame()
        card.setStyleSheet(
            "QFrame {"
            "  background-color: #2b2b2b;"
            "  border-radius: 12px;"
            "  padding: 30px;"
            "}"
        )
        card_layout = QtWidgets.QVBoxLayout(card)
        card_layout.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.setSpacing(15)

        logo_lbl = QtWidgets.QLabel()
        logo_pixmap = QtGui.QPixmap()
        icon_path = project_root() / "assets" / "icon.png"
        if icon_path.is_file():
            logo_pixmap = QtGui.QPixmap(str(icon_path))

        if not logo_pixmap.isNull():
            logo_lbl.setPixmap(
                logo_pixmap.scaled(
                    120, 120, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation
                )
            )
        logo_lbl.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.addWidget(logo_lbl)

        title = QtWidgets.QLabel("SortingHat")
        title.setStyleSheet("font-size: 26px; font-weight: bold; color: #ffb300;")
        title.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.addWidget(title)

        desc = QtWidgets.QLabel("AI File Organizer & Duplicate Manager")
        desc.setStyleSheet("font-size: 14px; color: #d0d0d0;")
        desc.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.addWidget(desc)

        from sortinghat import __version__
        version = QtWidgets.QLabel(f"Version {__version__}")
        version.setStyleSheet("font-size: 12px; color: #888; font-family: monospace;")
        version.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.addWidget(version)

        github = QtWidgets.QLabel(
            '<a href="https://github.com/minhaj14d/sortinghat" '
            'style="color: #ffb300; font-weight: bold; text-decoration: none;">GitHub Repository</a>'
        )
        github.setOpenExternalLinks(True)
        github.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.addWidget(github)

        copyright_lbl = QtWidgets.QLabel("© Minhaj")
        copyright_lbl.setStyleSheet("font-size: 11px; color: #666;")
        copyright_lbl.setAlignment(QtCore.Qt.AlignCenter)
        card_layout.addWidget(copyright_lbl)

        about_layout.addWidget(card)

    def load_settings(self) -> None:
        path = config_path("defaults.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                defaults = json.load(f)
        except Exception:
            defaults = {}

        default_modes = defaults.get("default_modes", ["file_type"])
        self.settings_mode_filetype.setChecked("file_type" in default_modes)
        self.settings_mode_date.setChecked("date" in default_modes)
        self.settings_mode_app.setChecked("app" in default_modes)
        self.settings_mode_size.setChecked("size" in default_modes)
        self.settings_mode_semantic.setChecked("semantic" in default_modes)

        self.mode_filetype.setChecked("file_type" in default_modes)
        self.mode_date.setChecked("date" in default_modes)
        self.mode_app.setChecked("app" in default_modes)
        self.mode_size.setChecked("size" in default_modes)
        self.mode_semantic.setChecked("semantic" in default_modes)

        skip_mb = defaults.get("skip_semantic_mb", 25)
        self.settings_skip_spin.setValue(skip_mb)
        self.skip_semantic_spin.setValue(skip_mb)

        semantic_enabled = defaults.get("semantic_enabled", True)
        self.settings_semantic_chk.setChecked(semantic_enabled)
        self.mode_semantic.setEnabled(semantic_enabled)

        dedup_enabled = defaults.get("dedup_enabled", True)
        self.settings_dedup_chk.setChecked(dedup_enabled)
        self.sidebar.item(1).setHidden(not dedup_enabled)

        rename_enabled = defaults.get("rename_suggestions_enabled", True)
        self.settings_rename_chk.setChecked(rename_enabled)
        self.iso_rename_checkbox.setChecked(rename_enabled)

        source_history = defaults.get("source_history", [])
        for p in source_history:
            self.source_combo._add_to_history(p)
        dest_history = defaults.get("dest_history", [])
        for p in dest_history:
            self.dest_combo._add_to_history(p)

    def save_settings(self) -> None:
        self.mode_filetype.setChecked(self.settings_mode_filetype.isChecked())
        self.mode_date.setChecked(self.settings_mode_date.isChecked())
        self.mode_app.setChecked(self.settings_mode_app.isChecked())
        self.mode_size.setChecked(self.settings_mode_size.isChecked())
        self.mode_semantic.setChecked(self.settings_mode_semantic.isChecked())

        self.skip_semantic_spin.setValue(self.settings_skip_spin.value())
        self.iso_rename_checkbox.setChecked(self.settings_rename_chk.isChecked())

        path = config_path("defaults.json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}

        modes = []
        if self.settings_mode_filetype.isChecked():
            modes.append("file_type")
        if self.settings_mode_date.isChecked():
            modes.append("date")
        if self.settings_mode_app.isChecked():
            modes.append("app")
        if self.settings_mode_size.isChecked():
            modes.append("size")
        if self.settings_mode_semantic.isChecked():
            modes.append("semantic")

        data["default_modes"] = modes
        data["skip_semantic_mb"] = self.settings_skip_spin.value()
        data["semantic_enabled"] = self.settings_semantic_chk.isChecked()
        data["dedup_enabled"] = self.settings_dedup_chk.isChecked()
        data["rename_suggestions_enabled"] = self.settings_rename_chk.isChecked()

        data["source_history"] = [
            self.source_combo.itemText(i) for i in range(self.source_combo.count())
        ][:10]
        data["dest_history"] = [
            self.dest_combo.itemText(i) for i in range(self.dest_combo.count())
        ][:10]

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            QtWidgets.QMessageBox.information(self, "Settings", "Settings saved successfully.")

            self.sidebar.item(1).setHidden(not self.settings_dedup_chk.isChecked())
            self.mode_semantic.setEnabled(self.settings_semantic_chk.isChecked())
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Settings", f"Failed to save settings: {exc}")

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

    def _select_folder(self, combo: HistoryPathComboBox) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self,
            "Select folder",
            str(Path.home()),
        )
        if path:
            combo.setEditText(path)
            combo._add_to_history(path)

    def browse_rename_folder(self) -> None:
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select folder to rename", str(Path.home())
        )
        if path:
            self.rename_combo.setEditText(path)
            self.rename_combo._add_to_history(path)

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

        source = Path(self.source_combo.currentText()).expanduser()
        dest = Path(self.dest_combo.currentText()).expanduser()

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
        # Set progress bar to loading mode (busy animation)
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setValue(0)
        self._dest_root = dest
        self.dedup_button.setEnabled(False)

        # Save to history dropdown
        self.source_combo._add_to_history(str(source))
        self.dest_combo._add_to_history(str(dest))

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
            progress_callback=None,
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
        # Restore normal progress range once we have progress updates
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 100)
        percent = int(current * 100 / total) if total > 0 else 0
        self.progress_bar.setValue(percent)

    @QtCore.Slot(int, int, object)
    def _on_finished(
        self,
        files_processed: int,
        files_moved: int,
        move_log_path: Optional[Path],
    ) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.dedup_button.setEnabled(True)
        if hasattr(self, "_current_dedup_report") and self._current_dedup_report:
            self.delete_button.setEnabled(len(self._current_dedup_report.groups) > 0)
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
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.dedup_button.setEnabled(True)
        if hasattr(self, "_current_dedup_report") and self._current_dedup_report:
            self.delete_button.setEnabled(len(self._current_dedup_report.groups) > 0)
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

        source = Path(self.source_combo.currentText()).expanduser()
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
        self.delete_button.setEnabled(False)

        # Clear scroll layout cards
        while self.scroll_layout.count():
            item = self.scroll_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        self.dedup_log.clear()
        self.dash_space_bar.setRange(0, 0)  # Loading animation
        self.dash_total_files_lbl.setText("Scanning duplicates...")
        self.dedup_log.append("Dedup scan started")

        self.source_combo._add_to_history(str(source))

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
            self._current_files = file_entries
        except Exception as exc:
            self.dedup_log.append(f"Error during file scanning: {exc}")
            self.dedup_button.setEnabled(True)
            self.start_button.setEnabled(True)
            self.undo_button.setEnabled(True)
            self.strategy_combo.setEnabled(True)
            self.dash_space_bar.setRange(0, 100)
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
        self.dash_space_bar.setRange(0, 100)
        self.show_dedup_results(report)

        total_groups = len(report.groups)
        wasted_mb = report.wasted_space() / (1024 * 1024)

        duration = time.time() - self._dedup_start_time if hasattr(self, "_dedup_start_time") else 0
        log_msgs = [
            f"Found {total_groups} duplicate groups",
            f"Wasted space: {wasted_mb:.2f} MB",
            f"Completed in {duration:.2f} seconds",
        ]
        for msg in log_msgs:
            self.dedup_log.append(msg)
            logger.info(msg)

        self.dedup_button.setEnabled(True)
        self.start_button.setEnabled(True)
        self.undo_button.setEnabled(True)
        self.strategy_combo.setEnabled(True)

    def show_dedup_results(self, report: DedupReport) -> None:
        while self.scroll_layout.count():
            item = self.scroll_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        total_groups = len(report.groups)
        strategy = self.strategy_combo.currentIndex()

        total_wasted = 0
        total_size = 0
        duplicate_files_count = 0

        for group in report.groups:
            keep_file = self._select_keep_file(group.files, strategy, group.hash)
            total_size += group.total_size()
            total_wasted += sum(f.size for f in group.files if f.path != keep_file.path)
            duplicate_files_count += sum(1 for f in group.files if f.path != keep_file.path)

        wasted_gb = total_wasted / (1024 * 1024 * 1024)

        self.dash_total_files_lbl.setText(f"Total Duplicate Files: {duplicate_files_count}")
        self.dash_total_space_lbl.setText(
            f"Reclaimable Storage: {wasted_gb:.3f} GB ({total_wasted / (1024 * 1024):.2f} MB)"
        )

        pct = int(total_wasted * 100 / total_size) if total_size > 0 else 0
        self.dash_space_bar.setValue(pct)

        self.export_button.setEnabled(total_groups > 0)
        self.delete_button.setEnabled(total_groups > 0)
        self._current_dedup_report = report

        for idx, group in enumerate(report.groups, start=1):
            keep_file = self._select_keep_file(group.files, strategy, group.hash)
            card = DuplicateGroupCard(
                group_id=f"dup-{idx:05d}",
                group=group,
                keep_file=keep_file,
                select_keep_callback=self.on_manual_keep_select,
                parent=self.scroll_content,
            )
            self.scroll_layout.addWidget(card)

    def on_manual_keep_select(self, group: object, file_idx: int) -> None:
        selected_file = group.files[file_idx]
        self._manual_keep_selections[group.hash] = selected_file
        self.show_dedup_results(self._current_dedup_report)

    def _select_keep_file(self, files: List[FileEntry], strategy: int, group_hash: str | None = None) -> FileEntry:
        if not files:
            raise ValueError("Empty file list")

        if group_hash and group_hash in self._manual_keep_selections:
            manual_file = self._manual_keep_selections[group_hash]
            if any(f.path == manual_file.path for f in files):
                return manual_file

        if strategy == 0:
            return files[0]
        elif strategy == 1:
            try:
                return max(files, key=lambda f: f.path.stat().st_mtime if f.path.exists() else 0)
            except Exception:
                return files[0]
        elif strategy == 2:
            return max(files, key=lambda f: f.size)
        elif strategy == 3:
            def downloads_priority(f: FileEntry) -> int:
                path_str = str(f.path).lower()
                return 1 if "downloads" in path_str else 0
            return min(files, key=downloads_priority)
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
            "JSON Files (*.json)",
        )
        if not path:
            return

        try:
            report_dict = {
                "total_groups": len(self._current_dedup_report.groups),
                "total_duplicates": self._current_dedup_report.total_duplicates(),
                "wasted_bytes": self._current_dedup_report.wasted_space(),
                "wasted_mb": f"{self._current_dedup_report.wasted_space() / (1024 * 1024):.2f}",
                "groups": [],
            }

            strategy = self.strategy_combo.currentIndex()
            for group in self._current_dedup_report.groups:
                keep = self._select_keep_file(group.files, strategy, group.hash)
                group_data = {
                    "hash": group.hash,
                    "total_size": group.total_size(),
                    "recommended_keep": str(keep.path),
                    "files": [
                        {
                            "path": str(f.path),
                            "size": f.size,
                            "is_keep": f.path == keep.path,
                        }
                        for f in group.files
                    ],
                }
                report_dict["groups"].append(group_data)

            with open(path, "w", encoding="utf-8") as f:
                json.dump(report_dict, f, indent=2)

            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                f"Report successfully saved to {path}",
            )
        except Exception as exc:
            QtWidgets.QMessageBox.critical(
                self,
                "SortingHat",
                f"Failed to export report: {exc}",
            )

    def start_deletion(self) -> None:
        if hasattr(self, "_delete_worker") and self._delete_worker and self._delete_worker.isRunning():
            return
        if hasattr(self, "_dedup_worker") and self._dedup_worker and self._dedup_worker.isRunning():
            return
        if self._worker_thread is not None and self._worker_thread.isRunning():
            return

        if not hasattr(self, "_current_dedup_report") or not self._current_dedup_report:
            return

        strategy = self.strategy_combo.currentIndex()
        to_delete: List[Path] = []
        total_wasted_bytes = 0

        for group in self._current_dedup_report.groups:
            keep = self._select_keep_file(group.files, strategy, group.hash)
            for f in group.files:
                if f.path != keep.path:
                    to_delete.append(f.path)
                    total_wasted_bytes += f.size

        if not to_delete:
            QtWidgets.QMessageBox.information(
                self,
                "SortingHat",
                "No duplicate files found to delete.",
            )
            return

        wasted_mb = total_wasted_bytes / (1024 * 1024)
        confirm = QtWidgets.QMessageBox.question(
            self,
            "Confirm Deletion",
            f"Are you sure you want to move {len(to_delete)} duplicate files to the Recycle Bin?\n"
            f"This will reclaim approximately {wasted_mb:.2f} MB of space.",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if confirm != QtWidgets.QMessageBox.Yes:
            return

        self.dedup_button.setEnabled(False)
        self.start_button.setEnabled(False)
        self.undo_button.setEnabled(False)
        self.strategy_combo.setEnabled(False)
        self.export_button.setEnabled(False)
        self.delete_button.setEnabled(False)

        self.dedup_log.append("\nStarting duplicate deletion...")

        self._delete_worker = DeleteWorker(to_delete, self)
        self._delete_worker.progress.connect(self.on_delete_progress)
        self._delete_worker.finished.connect(self.on_delete_finished)
        self._delete_worker.start()

    @QtCore.Slot(int, int, str)
    def on_delete_progress(self, current: int, total: int, file_path: str) -> None:
        msg = f"[{current}/{total}] Trashed: {file_path}"
        self.dedup_log.append(msg)
        logger.info(msg)

    @QtCore.Slot(int, list)
    def on_delete_finished(self, deleted_count: int, errors: list) -> None:
        self.dedup_log.append(f"\nFinished: Trashed {deleted_count} files successfully.")
        logger.info(f"Trashed {deleted_count} files successfully.")

        if errors:
            self.dedup_log.append(f"Encountered {len(errors)} errors during deletion:")
            logger.warning(f"Encountered {len(errors)} errors during duplicate deletion.")
            for path, err in errors[:10]:
                self.dedup_log.append(f"  - {path}: {err}")
            if len(errors) > 10:
                self.dedup_log.append(f"  ... and {len(errors) - 10} more errors.")

        self.dedup_log.append("Refreshing duplicate scan...")

        self.dedup_button.setEnabled(True)
        self.start_button.setEnabled(True)
        self.undo_button.setEnabled(True)
        self.strategy_combo.setEnabled(True)

        self.start_deduplication()

    # RENAME TOOLS MODULE METHODS
    def start_rename_scan(self) -> None:
        folder = Path(self.rename_combo.currentText()).expanduser()
        if not folder.is_dir():
            QtWidgets.QMessageBox.warning(self, "Rename Tools", "Please select a valid folder.")
            return

        self.rename_scan_btn.setEnabled(False)
        self.rename_exec_btn.setEnabled(False)
        self.rename_table.setRowCount(0)
        self.rename_log.clear()
        self.rename_log.append("Scanning folder for rename suggestions...")

        self.rename_combo._add_to_history(str(folder))

        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            files_metadata = scan_directory(folder, include_subdirectories=False)
            self._rename_files_list = []

            row_idx = 0
            for file_meta in files_metadata:
                from sortinghat.rename_tools import suggest_iso_rename

                suggested = suggest_iso_rename(file_meta.path)
                original = file_meta.path.name

                if original == suggested:
                    continue

                self.rename_table.insertRow(row_idx)

                chk_widget = QtWidgets.QWidget()
                chk_layout = QtWidgets.QHBoxLayout(chk_widget)
                chk_layout.setContentsMargins(0, 0, 0, 0)
                chk_layout.setAlignment(QtCore.Qt.AlignCenter)
                chk = QtWidgets.QCheckBox()
                chk.setChecked(True)
                chk_layout.addWidget(chk)
                self.rename_table.setCellWidget(row_idx, 0, chk_widget)

                self.rename_table.setItem(row_idx, 1, QtWidgets.QTableWidgetItem(original))

                sug_item = QtWidgets.QTableWidgetItem(suggested)
                sug_item.setForeground(QtGui.QBrush(QtCore.Qt.green))
                self.rename_table.setItem(row_idx, 2, sug_item)

                diff_str = f"{original}  →  {suggested}"
                diff_item = QtWidgets.QTableWidgetItem(diff_str)
                self.rename_table.setItem(row_idx, 3, diff_item)

                self._rename_files_list.append((file_meta.path, folder / suggested, chk))
                row_idx += 1

            self.rename_log.append(f"Found {row_idx} suggestion(s).")
            if row_idx > 0:
                self.rename_exec_btn.setEnabled(True)
        except Exception as exc:
            self.rename_log.append(f"Error scanning: {exc}")
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            self.rename_scan_btn.setEnabled(True)

    def execute_rename(self) -> None:
        if not hasattr(self, "_rename_files_list") or not self._rename_files_list:
            return

        tasks = []
        for old_path, new_path, chk in self._rename_files_list:
            if chk.isChecked():
                tasks.append((old_path, new_path))

        if not tasks:
            QtWidgets.QMessageBox.information(self, "Rename Tools", "No files selected for renaming.")
            return

        confirm = QtWidgets.QMessageBox.question(
            self,
            "Confirm Rename",
            f"Are you sure you want to rename {len(tasks)} files?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if confirm != QtWidgets.QMessageBox.Yes:
            return

        self.rename_scan_btn.setEnabled(False)
        self.rename_exec_btn.setEnabled(False)

        self.rename_log.append("\nStarting rename process...")

        self._rename_worker = RenameWorker(tasks, self)
        self._rename_worker.progress.connect(self.on_rename_progress)
        self._rename_worker.finished.connect(self.on_rename_finished)
        self._rename_worker.start()

    @QtCore.Slot(int, int, str)
    def on_rename_progress(self, current: int, total: int, file_name: str) -> None:
        self.rename_log.append(f"[{current}/{total}] Renamed: {file_name}")

    @QtCore.Slot(int, list)
    def on_rename_finished(self, renamed_count: int, errors: list) -> None:
        self.rename_log.append(f"\nFinished: Successfully renamed {renamed_count} files.")
        if errors:
            self.rename_log.append(f"Encountered {len(errors)} errors:")
            for path, err in errors:
                self.rename_log.append(f"  - {path}: {err}")

        self.rename_scan_btn.setEnabled(True)
        self._rename_files_list = []
        self.rename_table.setRowCount(0)
