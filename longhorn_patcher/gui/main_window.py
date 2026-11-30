"""Main Plex-themed window and background worker for LonghornPatcher."""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QTextCharFormat, QColor, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..patcher import LonghornPatcherEngine, PatchOptions, PatchResult
from ..paths import ProjectPaths
from ..textmode_inf import find_inf_directories, is_textmode_driver_present
from ..tools import CancelledError, ToolExecutionError, is_admin
from .theme import (
    create_longhorn_orb_pixmap,
    ensure_default_gui_assets,
    load_plex_icon,
    load_plex_stylesheet,
)
from .widgets import (
    LonghornAnalogClock,
    PlexSidebarPanel,
    PlexTaskCard,
    PlexTitleBar,
)


class PatchWorker(QObject):
    """Runs ISO patching jobs on a background thread."""

    log_line = Signal(str)
    progress_changed = Signal(int, str)
    iso_finished = Signal(object)  # PatchResult
    all_finished = Signal(int, int)  # succeeded, failed
    cancelled = Signal()
    failed = Signal(str)

    def __init__(
        self,
        paths: ProjectPaths,
        iso_paths: list[Path],
        options: PatchOptions,
    ) -> None:
        super().__init__()
        self.paths = paths
        self.iso_paths = iso_paths
        self.options = options
        self.cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        engine = LonghornPatcherEngine(self.paths)
        succeeded = 0
        failed = 0
        total = len(self.iso_paths)

        for index, iso_path in enumerate(self.iso_paths, start=1):
            if self.cancel_event.is_set():
                self.cancelled.emit()
                return

            self.log_line.emit(f"=== [{index}/{total}] Starting {iso_path.name} ===")
            try:
                result = engine.patch_iso(
                    iso_path,
                    self.options,
                    log=lambda line: self.log_line.emit(line),
                    progress=lambda pct, msg, idx=index: self.progress_changed.emit(
                        int(((idx - 1) * 100 + pct) / total),
                        f"[{idx}/{total}] {msg}",
                    ),
                    cancel_event=self.cancel_event,
                )
                succeeded += 1
                self.iso_finished.emit(result)
            except CancelledError:
                self.log_line.emit("[CANCELLED] Patching stopped by user.")
                self.cancelled.emit()
                return
            except (ToolExecutionError, OSError) as exc:
                failed += 1
                self.log_line.emit(f"[ERROR] {iso_path.name}: {exc}")

        self.all_finished.emit(succeeded, failed)


class LonghornPatcherWindow(QMainWindow):
    """Windows Longhorn Milestone 6/7 Plex-themed main GUI window."""

    def __init__(self, paths: ProjectPaths | None = None) -> None:
        super().__init__()
        self.paths = paths or ProjectPaths.discover()
        self.paths.ensure_directories()
        ensure_default_gui_assets(self.paths.resources_gui)

        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        )
        self.setMinimumSize(940, 680)
        self.resize(1060, 750)
        self.setWindowTitle(f"LonghornPatcher v{__version__}")
        self.setWindowIcon(load_plex_icon(self.paths.resources_gui))

        self._worker_thread: QThread | None = None
        self._worker: PatchWorker | None = None

        self._build_ui()
        self.setStyleSheet(load_plex_stylesheet(self.paths.resources_gui))
        self.refresh_status()

    def _build_ui(self) -> None:
        root_frame = QWidget()
        root_frame.setObjectName("PlexRootFrame")
        self.setCentralWidget(root_frame)

        root_layout = QVBoxLayout(root_frame)
        root_layout.setContentsMargins(1, 1, 1, 1)
        root_layout.setSpacing(0)

        # Custom Plex Title Bar
        self.title_bar = PlexTitleBar(
            f"LonghornPatcher v{__version__}  —  Windows Longhorn ISO & Driver Utility",
            icon_pixmap=create_longhorn_orb_pixmap(20),
            parent=root_frame,
        )
        root_layout.addWidget(self.title_bar)

        # Body split: Left Plex Task Pane + Right Workspace
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        root_layout.addWidget(body, 1)

        # Left Plex Sidebar
        self.sidebar = PlexSidebarPanel(self.paths.resources_gui)
        self.sidebar.setFixedWidth(262)
        sb_layout = QVBoxLayout(self.sidebar)
        sb_layout.setContentsMargins(10, 10, 10, 10)
        sb_layout.setSpacing(10)

        # Card 1: Environment & Resources
        res_card = PlexTaskCard("Resources & Drivers")
        self.lbl_acpi_status = QLabel()
        self.lbl_ahci_status = QLabel()
        self.lbl_chipset_status = QLabel()
        self.lbl_tools_status = QLabel()
        self.lbl_admin_status = QLabel()
        for lbl in (
            self.lbl_acpi_status,
            self.lbl_ahci_status,
            self.lbl_chipset_status,
            self.lbl_tools_status,
            self.lbl_admin_status,
        ):
            lbl.setWordWrap(True)
            res_card.body_layout.addWidget(lbl)

        btn_swap_acpi = QPushButton("Swap root acpi.sys...")
        btn_swap_acpi.setObjectName("SidebarLinkButton")
        btn_swap_acpi.clicked.connect(self._on_swap_acpi)
        res_card.body_layout.addWidget(btn_swap_acpi)

        btn_refresh = QPushButton("Refresh All Status")
        btn_refresh.setObjectName("SidebarLinkButton")
        btn_refresh.clicked.connect(self.refresh_status)
        res_card.body_layout.addWidget(btn_refresh)
        sb_layout.addWidget(res_card)

        # Card 2: Quick Folders
        folders_card = PlexTaskCard("Folder Shortcuts")
        for label, target in (
            ("Open input-isos/", self.paths.input_isos),
            ("Open output-isos/", self.paths.output_isos),
            ("Open drivers/ahci/", self.paths.drivers_ahci),
            ("Open drivers/chipset/", self.paths.drivers_chipset),
            ("Open resources/", self.paths.resources),
        ):
            btn = QPushButton(label)
            btn.setObjectName("SidebarLinkButton")
            btn.clicked.connect(lambda _checked=False, p=target: self._open_folder(p))
            folders_card.body_layout.addWidget(btn)

        btn_wipe_temp = QPushButton("Wipe resources/temp/ Now")
        btn_wipe_temp.setObjectName("SidebarLinkButton")
        btn_wipe_temp.clicked.connect(self._on_wipe_temp_clicked)
        folders_card.body_layout.addWidget(btn_wipe_temp)
        sb_layout.addWidget(folders_card)

        sb_layout.addStretch(1)

        # Classic Longhorn Sidebar Analog Clock + Plex badge
        clock_box = QWidget()
        clock_layout = QVBoxLayout(clock_box)
        clock_layout.setContentsMargins(0, 4, 0, 2)
        clock_layout.setSpacing(4)
        clock_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.clock_widget = LonghornAnalogClock()
        clock_layout.addWidget(self.clock_widget, 0, Qt.AlignmentFlag.AlignHCenter)

        plex_badge = QLabel("Milestone 6/7 Plex Shell\nBuild Engine Ready")
        plex_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        plex_badge.setStyleSheet("color: #DCE9FF; font-size: 8pt; font-weight: 600;")
        clock_layout.addWidget(plex_badge)
        sb_layout.addWidget(clock_box)

        body_layout.addWidget(self.sidebar)

        # Main Workspace Area
        main_area = QWidget()
        main_area.setObjectName("PlexMainArea")
        main_layout = QVBoxLayout(main_area)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        body_layout.addWidget(main_area, 1)

        # Plex Banner Header
        banner = QFrame()
        banner.setObjectName("PlexBanner")
        banner.setFixedHeight(68)
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(14, 8, 14, 8)
        banner_layout.setSpacing(12)

        orb_lbl = QLabel()
        orb_lbl.setPixmap(create_longhorn_orb_pixmap(42))
        banner_layout.addWidget(orb_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title_lbl = QLabel("Windows Longhorn ISO Patcher")
        title_lbl.setObjectName("BannerTitle")
        subtitle_lbl = QLabel(
            "Patches modified acpi.sys, injects AHCI/chipset drivers, and rebuilds bootable ISOs."
        )
        subtitle_lbl.setObjectName("BannerSubtitle")
        text_col.addWidget(title_lbl)
        text_col.addWidget(subtitle_lbl)
        banner_layout.addLayout(text_col, 1)

        self.btn_start = QPushButton("Start Patching")
        self.btn_start.setObjectName("PrimaryPatchButton")
        self.btn_start.clicked.connect(self._on_start_patching)
        banner_layout.addWidget(self.btn_start)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._on_cancel_patching)
        banner_layout.addWidget(self.btn_cancel)

        main_layout.addWidget(banner)

        # Workspace Content Cards
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(12, 10, 12, 10)
        content_layout.setSpacing(10)
        main_layout.addWidget(content, 1)

        # Input ISOs Queue Card
        iso_group = QGroupBox("Input ISO Queue (input-isos/)")
        iso_group.setProperty("class", "PlexCard")
        iso_layout = QVBoxLayout(iso_group)
        iso_layout.setSpacing(6)

        self.iso_list = QListWidget()
        self.iso_list.setMinimumHeight(95)
        iso_layout.addWidget(self.iso_list)

        iso_btn_row = QHBoxLayout()
        btn_add_iso = QPushButton("Add ISO...")
        btn_add_iso.clicked.connect(self._on_add_iso)
        btn_sel_all = QPushButton("Select All")
        btn_sel_all.clicked.connect(lambda: self._set_all_isos_checked(True))
        btn_sel_none = QPushButton("Select None")
        btn_sel_none.clicked.connect(lambda: self._set_all_isos_checked(False))
        btn_ref_iso = QPushButton("Refresh")
        btn_ref_iso.clicked.connect(self.refresh_status)

        iso_btn_row.addWidget(btn_add_iso)
        iso_btn_row.addWidget(btn_sel_all)
        iso_btn_row.addWidget(btn_sel_none)
        iso_btn_row.addStretch(1)
        iso_btn_row.addWidget(btn_ref_iso)
        iso_layout.addLayout(iso_btn_row)
        content_layout.addWidget(iso_group)

        # Patch Options Card
        opts_group = QGroupBox("Patching && Build Options")
        opts_group.setProperty("class", "PlexCard")
        opts_grid = QGridLayout(opts_group)
        opts_grid.setHorizontalSpacing(14)
        opts_grid.setVerticalSpacing(6)

        self.chk_acpi = QCheckBox("Patch root acpi.sys into ISO / WIM")
        self.chk_acpi.setChecked(True)
        self.chk_ahci = QCheckBox("Inject drivers/ahci/ (Text-mode + WinPE)")
        self.chk_ahci.setChecked(True)
        self.chk_chipset = QCheckBox("Inject drivers/chipset/ (PnP $OEM$ / WIM)")
        self.chk_chipset.setChecked(True)
        self.chk_wipe_temp = QCheckBox("Auto-wipe resources/temp/ after rebuild")
        self.chk_wipe_temp.setChecked(True)

        opts_grid.addWidget(self.chk_acpi, 0, 0)
        opts_grid.addWidget(self.chk_ahci, 0, 1)
        opts_grid.addWidget(self.chk_chipset, 1, 0)
        opts_grid.addWidget(self.chk_wipe_temp, 1, 1)

        lbl_suffix = QLabel("Output filename suffix:")
        self.edit_suffix = QLineEdit("_patched")
        self.edit_suffix.setMaximumWidth(160)

        lbl_label = QLabel("Volume label override:")
        self.edit_vol_label = QLineEdit()
        self.edit_vol_label.setPlaceholderText("Auto (from source ISO)")
        self.edit_vol_label.setMinimumWidth(180)
        self.edit_vol_label.setMaximumWidth(240)

        suffix_row = QHBoxLayout()
        suffix_row.addWidget(lbl_suffix)
        suffix_row.addWidget(self.edit_suffix)
        suffix_row.addSpacing(14)
        suffix_row.addWidget(lbl_label)
        suffix_row.addWidget(self.edit_vol_label)
        suffix_row.addStretch(1)
        opts_grid.addLayout(suffix_row, 2, 0, 1, 2)

        content_layout.addWidget(opts_group)

        # Progress & Log Output Card
        log_group = QGroupBox("Build Progress && Output Log")
        log_group.setProperty("class", "PlexCard")
        log_layout = QVBoxLayout(log_group)
        log_layout.setSpacing(6)

        self.lbl_progress_step = QLabel("Idle — Ready to patch Longhorn ISOs.")
        log_layout.addWidget(self.lbl_progress_step)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("PlexProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        log_layout.addWidget(self.progress_bar)

        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("PlexLogConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMinimumHeight(105)
        log_layout.addWidget(self.log_console, 1)

        log_btn_row = QHBoxLayout()
        btn_clear_log = QPushButton("Clear Log")
        btn_clear_log.clicked.connect(self.log_console.clear)
        btn_save_log = QPushButton("Save Log...")
        btn_save_log.clicked.connect(self._on_save_log)
        log_btn_row.addStretch(1)
        log_btn_row.addWidget(btn_clear_log)
        log_btn_row.addWidget(btn_save_log)
        log_layout.addLayout(log_btn_row)

        content_layout.addWidget(log_group, 1)

        # Status bar + resize grip
        self.status_bar = QStatusBar()
        self.status_bar.setSizeGripEnabled(False)
        self.status_bar.showMessage(f"Workspace: {self.paths.root}")
        grip = QSizeGrip(self.status_bar)
        self.status_bar.addPermanentWidget(grip)
        root_layout.addWidget(self.status_bar)

    def refresh_status(self) -> None:
        """Re-scan root ``acpi.sys``, ``drivers/``, ``resources/``, and ``input-isos/``."""
        self.paths = ProjectPaths.discover(self.paths.root)
        self.paths.ensure_directories()

        # acpi.sys status
        if self.paths.acpi_sys.is_file():
            size_kb = self.paths.acpi_sys.stat().st_size / 1024.0
            sha_short = hashlib.sha256(self.paths.acpi_sys.read_bytes()).hexdigest()[:8]
            self.lbl_acpi_status.setText(f"acpi.sys: READY ({size_kb:.1f} KB, #{sha_short})")
            self.lbl_acpi_status.setProperty("class", "SidebarStatusOk")
        else:
            self.lbl_acpi_status.setText("acpi.sys: MISSING (place in root)")
            self.lbl_acpi_status.setProperty("class", "SidebarStatusBad")

        # AHCI status
        ahci_ready = is_textmode_driver_present(self.paths.drivers_ahci)
        oems = list(self.paths.drivers_ahci.rglob("txtsetup.oem"))
        if ahci_ready:
            self.lbl_ahci_status.setText(f"drivers/ahci: READY ({len(oems)} txtsetup.oem)")
            self.lbl_ahci_status.setProperty("class", "SidebarStatusOk")
        else:
            self.lbl_ahci_status.setText("drivers/ahci: Empty")
            self.lbl_ahci_status.setProperty("class", "SidebarStatusWarn")

        # Chipset status
        chipset_dirs = find_inf_directories(self.paths.drivers_chipset)
        if chipset_dirs:
            self.lbl_chipset_status.setText(f"drivers/chipset: READY ({len(chipset_dirs)} folder(s))")
            self.lbl_chipset_status.setProperty("class", "SidebarStatusOk")
        else:
            self.lbl_chipset_status.setText("drivers/chipset: Empty")
            self.lbl_chipset_status.setProperty("class", "SidebarStatusWarn")

        # Tools status
        has_7z = self.paths.seven_zip.is_file()
        has_oscdimg = self.paths.oscdimg.is_file()
        has_boot = self.paths.boot_bin.is_file()
        if has_7z and has_oscdimg:
            self.lbl_tools_status.setText(
                f"Tools: 7z OK | oscdimg OK | boot.bin {'OK' if has_boot else 'Fallback N/A'}"
            )
            self.lbl_tools_status.setProperty("class", "SidebarStatusOk")
        else:
            missing = []
            if not has_7z:
                missing.append("7z.exe")
            if not has_oscdimg:
                missing.append("oscdimg.exe")
            self.lbl_tools_status.setText(f"Tools MISSING: {', '.join(missing)}")
            self.lbl_tools_status.setProperty("class", "SidebarStatusBad")

        # Admin / DISM status
        if is_admin():
            self.lbl_admin_status.setText("Privileges: Administrator (DISM WIM OK)")
            self.lbl_admin_status.setProperty("class", "SidebarStatusOk")
        elif self.paths.wimlib_imagex is not None:
            self.lbl_admin_status.setText("Privileges: Standard (wimlib-imagex ready)")
            self.lbl_admin_status.setProperty("class", "SidebarStatusOk")
        else:
            self.lbl_admin_status.setText("Privileges: Standard (run as Admin for WIMs)")
            self.lbl_admin_status.setProperty("class", "SidebarStatusWarn")

        for lbl in (
            self.lbl_acpi_status,
            self.lbl_ahci_status,
            self.lbl_chipset_status,
            self.lbl_tools_status,
            self.lbl_admin_status,
        ):
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

        # Refresh ISO list while preserving checked state
        previously_unchecked = {
            self.iso_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.iso_list.count())
            if self.iso_list.item(i).checkState() == Qt.CheckState.Unchecked
        }
        self.iso_list.clear()
        isos = self.paths.list_input_isos()
        for iso in isos:
            size_mb = iso.stat().st_size / (1024 * 1024)
            item = QListWidgetItem(f"{iso.name}   ({size_mb:,.1f} MB)")
            item.setData(Qt.ItemDataRole.UserRole, str(iso))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            state = (
                Qt.CheckState.Unchecked
                if str(iso) in previously_unchecked
                else Qt.CheckState.Checked
            )
            item.setCheckState(state)
            self.iso_list.addItem(item)

        if not isos:
            placeholder = QListWidgetItem("No .iso files in input-isos/ — drop ISOs there or click 'Add ISO...'")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.iso_list.addItem(placeholder)

    def _set_all_isos_checked(self, checked: bool) -> None:
        target_state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.iso_list.count()):
            item = self.iso_list.item(i)
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(target_state)

    def _selected_isos(self) -> list[Path]:
        selected: list[Path] = []
        for i in range(self.iso_list.count()):
            item = self.iso_list.item(i)
            if (
                item.flags() & Qt.ItemFlag.ItemIsUserCheckable
                and item.checkState() == Qt.CheckState.Checked
            ):
                selected.append(Path(item.data(Qt.ItemDataRole.UserRole)))
        return selected

    def _open_folder(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        if hasattr(os, "startfile"):
            os.startfile(str(folder))  # type: ignore[attr-defined]

    def _on_swap_acpi(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Patched acpi.sys",
            str(self.paths.root),
            "ACPI Driver (acpi.sys);;System Drivers (*.sys);;All Files (*.*)",
        )
        if not chosen:
            return
        src = Path(chosen)
        if src.resolve() != self.paths.acpi_sys.resolve():
            shutil.copy2(src, self.paths.acpi_sys)
        self._append_log(f"[ACPI] Updated root acpi.sys from {src}")
        self.refresh_status()

    def _on_add_iso(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Longhorn ISO Image(s)",
            str(self.paths.input_isos),
            "ISO Images (*.iso);;All Files (*.*)",
        )
        if not files:
            return
        self.paths.ensure_directories()
        for f in files:
            src = Path(f)
            dest = self.paths.input_isos / src.name
            if src.resolve() != dest.resolve():
                shutil.copy2(src, dest)
                self._append_log(f"[INFO] Copied {src.name} into input-isos/")
        self.refresh_status()

    def _on_wipe_temp_clicked(self) -> None:
        self.paths.wipe_temp()
        self._append_log("[INFO] Wiped resources/temp/ scratch directory.")
        self.status_bar.showMessage("Temporary folder wiped.", 4000)

    def _on_save_log(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Save Build Log",
            str(self.paths.root / "longhorn_patcher.log"),
            "Log Files (*.log *.txt);;All Files (*.*)",
        )
        if dest:
            Path(dest).write_text(self.log_console.toPlainText(), encoding="utf-8")
            self.status_bar.showMessage(f"Saved log to {dest}", 4000)

    def _append_log(self, text: str) -> None:
        fmt = QTextCharFormat()
        upper = text.upper()
        if "[ERROR]" in upper or "[FAILED]" in upper:
            fmt.setForeground(QColor("#B41E1E"))
        elif "[WARN]" in upper:
            fmt.setForeground(QColor("#9E5B00"))
        elif "[DONE]" in upper or "[SUCCESS]" in upper:
            fmt.setForeground(QColor("#14702A"))
        elif "[STEP]" in upper or "===" in text:
            fmt.setForeground(QColor("#184B96"))
        else:
            fmt.setForeground(QColor("#1D2E49"))

        cursor = self.log_console.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text + "\n", fmt)
        self.log_console.setTextCursor(cursor)
        self.log_console.ensureCursorVisible()

    def _on_start_patching(self) -> None:
        self.refresh_status()
        targets = self._selected_isos()
        if not targets:
            QMessageBox.information(
                self,
                "No ISOs Selected",
                "Please place at least one .iso file in input-isos/ and check it before starting.",
            )
            return

        options = PatchOptions(
            patch_acpi=self.chk_acpi.isChecked(),
            inject_ahci=self.chk_ahci.isChecked(),
            inject_chipset=self.chk_chipset.isChecked(),
            wipe_temp=self.chk_wipe_temp.isChecked(),
            output_suffix=self.edit_suffix.text().strip() or "_patched",
            volume_label=self.edit_vol_label.text().strip() or None,
        )

        engine = LonghornPatcherEngine(self.paths)
        errors = engine.validate_environment(options)
        if errors:
            QMessageBox.critical(
                self,
                "Missing Required Resources",
                "Cannot start patching:\n\n• " + "\n• ".join(errors),
            )
            return

        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.progress_bar.setValue(0)
        self.lbl_progress_step.setText("Starting patch pipeline...")

        self._worker_thread = QThread(self)
        self._worker = PatchWorker(self.paths, targets, options)
        self._worker.moveToThread(self._worker_thread)

        self._worker_thread.started.connect(self._worker.run)
        self._worker.log_line.connect(self._append_log)
        self._worker.progress_changed.connect(self._on_progress_changed)
        self._worker.iso_finished.connect(self._on_iso_finished)
        self._worker.all_finished.connect(self._on_all_finished)
        self._worker.cancelled.connect(self._on_worker_cancelled)

        self._worker_thread.start()

    def _on_cancel_patching(self) -> None:
        if self._worker is not None:
            self.btn_cancel.setEnabled(False)
            self.lbl_progress_step.setText("Cancelling current operation...")
            self._worker.request_cancel()

    def _on_progress_changed(self, pct: int, label: str) -> None:
        self.progress_bar.setValue(max(0, min(100, pct)))
        self.lbl_progress_step.setText(label)

    def _on_iso_finished(self, result: PatchResult) -> None:
        self._append_log(
            f"[SUCCESS] Built {result.output_iso.name} ({result.layout.label}) in {result.elapsed_seconds:.1f}s"
        )

    def _cleanup_worker(self) -> None:
        if self._worker_thread is not None:
            self._worker_thread.quit()
            self._worker_thread.wait(3000)
            self._worker_thread.deleteLater()
            self._worker_thread = None
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.refresh_status()

    def _on_all_finished(self, succeeded: int, failed: int) -> None:
        self._cleanup_worker()
        self.progress_bar.setValue(100 if failed == 0 else self.progress_bar.value())
        self.lbl_progress_step.setText(
            f"Completed: {succeeded} succeeded, {failed} failed."
        )
        self.status_bar.showMessage(f"Finished ({succeeded} OK, {failed} failed)", 8000)
        if failed == 0:
            QMessageBox.information(
                self,
                "Patching Complete",
                f"Successfully patched {succeeded} ISO(s).\nOutput saved to:\n{self.paths.output_isos}",
            )
        else:
            QMessageBox.warning(
                self,
                "Completed with Errors",
                f"Patched {succeeded} ISO(s), {failed} failed. Check the output log for details.",
            )

    def _on_worker_cancelled(self) -> None:
        self._cleanup_worker()
        self.lbl_progress_step.setText("Cancelled by user.")
        self.status_bar.showMessage("Patching cancelled.", 5000)


def run_gui(paths: ProjectPaths | None = None) -> int:
    """Launch the LonghornPatcher Plex GUI application."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("LonghornPatcher")
    app.setApplicationVersion(__version__)
    window = LonghornPatcherWindow(paths)
    window.show()
    return app.exec()
