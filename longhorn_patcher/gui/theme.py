"""Longhorn Milestone 6 / early Milestone 7 Plex styling, palette, and asset helpers."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap

PLEX_QSS = """
QWidget {
    font-family: "Segoe UI", "Tahoma", "Arial", sans-serif;
    font-size: 9pt;
    color: #16243D;
}

QWidget#PlexRootFrame {
    background-color: #DCE7F7;
    border: 1px solid #1C4587;
}

QWidget#PlexMainArea {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #FFFFFF,
        stop: 0.15 #F5F9FF,
        stop: 1 #E9F1FC
    );
}

QFrame#PlexBanner {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #E5EFFD,
        stop: 0.65 #F5F9FF,
        stop: 1 #D2E3FA
    );
    border-bottom: 1px solid #9CB9E2;
}

QLabel#BannerTitle {
    font-size: 13pt;
    font-weight: 700;
    color: #143A75;
}

QLabel#BannerSubtitle {
    font-size: 8.5pt;
    color: #39598A;
}

QGroupBox.PlexCard {
    background-color: #F7FAFF;
    border: 1px solid #96B5DF;
    border-radius: 5px;
    margin-top: 10px;
    padding: 14px 8px 8px 8px;
    font-weight: 600;
    color: #1B4688;
}

QGroupBox.PlexCard::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 1px 6px;
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #FFFFFF,
        stop: 1 #DCE9FA
    );
    border: 1px solid #96B5DF;
    border-radius: 3px;
}

QFrame.SidebarCard {
    background-color: #ECF3FC;
    border: 1px solid #FFFFFF;
    border-radius: 6px;
}

QFrame.SidebarCardHeader {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #5C93DF,
        stop: 0.48 #3A71C4,
        stop: 0.52 #2E64B5,
        stop: 1 #2758A3
    );
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    border-bottom: 1px solid #1E4785;
}

QLabel.SidebarCardTitle {
    color: #FFFFFF;
    font-weight: 700;
    font-size: 8.5pt;
}

QLabel.SidebarStatusOk {
    color: #156A2C;
    font-weight: 600;
}

QLabel.SidebarStatusWarn {
    color: #9A5B00;
    font-weight: 600;
}

QLabel.SidebarStatusBad {
    color: #A61C1C;
    font-weight: 600;
}

QPushButton {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #FFFFFF,
        stop: 0.48 #EAF2FD,
        stop: 0.52 #D6E6FB,
        stop: 1 #E5EFFD
    );
    border: 1px solid #5B85C1;
    border-radius: 4px;
    padding: 5px 12px;
    color: #122E5C;
    font-weight: 600;
}

QPushButton:hover {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #FFFFFF,
        stop: 0.48 #DCECFD,
        stop: 0.52 #B8D7FA,
        stop: 1 #D2E6FC
    );
    border-color: #2B62B0;
}

QPushButton:pressed {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #BED8F7,
        stop: 1 #E2EEFC
    );
}

QPushButton:disabled {
    background-color: #EDF1F7;
    border-color: #B9C7DA;
    color: #7D8EA6;
}

QPushButton#PrimaryPatchButton {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #6BB2F8,
        stop: 0.45 #3B83D9,
        stop: 0.52 #246BC4,
        stop: 1 #367ED6
    );
    border: 1px solid #16478A;
    color: #FFFFFF;
    font-size: 9.5pt;
    font-weight: 700;
    padding: 6px 18px;
}

QPushButton#PrimaryPatchButton:hover {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #84C2FC,
        stop: 0.45 #4A92E6,
        stop: 0.52 #2E78D4,
        stop: 1 #4A94E8
    );
}

QPushButton#PrimaryPatchButton:disabled {
    background-color: #9BB7DC;
    border-color: #7D9AC2;
    color: #E7EEF8;
}

QPushButton#SidebarLinkButton {
    background-color: transparent;
    border: none;
    color: #1B4E9B;
    text-align: left;
    padding: 2px 4px;
    font-weight: 600;
}

QPushButton#SidebarLinkButton:hover {
    color: #0D6EFD;
    text-decoration: underline;
    background-color: rgba(164, 200, 245, 0.25);
    border-radius: 3px;
}

QListWidget {
    background-color: #FFFFFF;
    border: 1px solid #8CAAD6;
    border-radius: 4px;
    padding: 3px;
    outline: none;
}

QListWidget::item {
    padding: 5px 6px;
    border-radius: 3px;
}

QListWidget::item:selected {
    background-color: #D2E4FB;
    color: #0E2B5C;
}

QListWidget::item:hover {
    background-color: #EAF2FC;
}

QLineEdit {
    background-color: #FFFFFF;
    border: 1px solid #8CAAD6;
    border-radius: 3px;
    padding: 3px 6px;
    color: #16243D;
}

QLineEdit:focus {
    border-color: #2B6BC2;
}

QCheckBox {
    spacing: 6px;
    color: #162B4E;
}

QProgressBar#PlexProgress {
    background-color: #E3ECF8;
    border: 1px solid #6E91C4;
    border-radius: 4px;
    height: 18px;
    text-align: center;
    font-weight: 700;
    color: #102B54;
}

QProgressBar#PlexProgress::chunk {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #9CEB8F,
        stop: 0.45 #49C439,
        stop: 0.52 #2EB020,
        stop: 1 #6AD95B
    );
    border-radius: 3px;
    margin: 1px;
}

QPlainTextEdit#PlexLogConsole {
    background-color: #FAFBFD;
    border: 1px solid #8CAAD6;
    border-radius: 4px;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 8.5pt;
    color: #182942;
}

QStatusBar {
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #DDE9F8,
        stop: 1 #C5D8F2
    );
    border-top: 1px solid #8FAED9;
    color: #173664;
}
"""


def create_longhorn_orb_pixmap(size: int = 32) -> QPixmap:
    """Render a crisp Longhorn M6/M7 blue-glass 4-pane orb icon programmatically."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    margin = max(1, int(size * 0.06))
    diameter = size - margin * 2

    # Outer metallic ring
    ring_grad = QLinearGradient(0, margin, 0, size - margin)
    ring_grad.setColorAt(0.0, QColor("#E4F1FF"))
    ring_grad.setColorAt(0.5, QColor("#538AD4"))
    ring_grad.setColorAt(1.0, QColor("#183E7A"))
    painter.setBrush(ring_grad)
    painter.setPen(QColor("#133266"))
    painter.drawEllipse(margin, margin, diameter, diameter)

    # Inner deep Plex blue sphere
    inner_margin = margin + max(2, int(size * 0.07))
    inner_d = size - inner_margin * 2
    sphere_grad = QLinearGradient(0, inner_margin, 0, size - inner_margin)
    sphere_grad.setColorAt(0.0, QColor("#67B0FA"))
    sphere_grad.setColorAt(0.5, QColor("#296DC9"))
    sphere_grad.setColorAt(1.0, QColor("#143E7D"))
    painter.setBrush(sphere_grad)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(inner_margin, inner_margin, inner_d, inner_d)

    # Stylized 4-pane Longhorn flag inside orb
    cx = size / 2.0
    cy = size / 2.0
    pane_w = size * 0.20
    pane_h = size * 0.17
    gap = max(1.0, size * 0.05)

    panes = [
        (cx - pane_w - gap / 2, cy - pane_h - gap / 2, QColor("#F36B3B")),
        (cx + gap / 2, cy - pane_h - gap / 2, QColor("#7BC943")),
        (cx - pane_w - gap / 2, cy + gap / 2, QColor("#4BB3F7")),
        (cx + gap / 2, cy + gap / 2, QColor("#F7C83D")),
    ]
    for px, py, color in panes:
        path = QPainterPath()
        path.addRoundedRect(px, py, pane_w, pane_h, 1.5, 1.5)
        painter.fillPath(path, color)

    # Top glass sheen arc
    sheen_grad = QLinearGradient(0, inner_margin, 0, size * 0.55)
    sheen_grad.setColorAt(0.0, QColor(255, 255, 255, 150))
    sheen_grad.setColorAt(1.0, QColor(255, 255, 255, 10))
    painter.setBrush(sheen_grad)
    painter.drawEllipse(
        int(inner_margin + inner_d * 0.12),
        int(inner_margin + inner_d * 0.04),
        int(inner_d * 0.76),
        int(inner_d * 0.42),
    )

    painter.end()
    return pixmap


def load_plex_icon(gui_dir: Path) -> QIcon:
    """Load custom icon from ``resources/gui/`` if provided, else use built-in Plex orb."""
    for name in ("icon.ico", "icon.png", "longhorn_orb.png"):
        candidate = gui_dir / name
        if candidate.is_file():
            return QIcon(str(candidate))
    return QIcon(create_longhorn_orb_pixmap(48))


def load_plex_stylesheet(gui_dir: Path) -> str:
    """Return the Plex QSS stylesheet, appending optional ``resources/gui/plex_theme.qss``."""
    custom_qss = gui_dir / "plex_theme.qss"
    if custom_qss.is_file():
        try:
            extra = custom_qss.read_text(encoding="utf-8", errors="replace")
            return PLEX_QSS + "\n" + extra
        except OSError:
            pass
    return PLEX_QSS


def ensure_default_gui_assets(gui_dir: Path) -> None:
    """Save default Plex orb icon into ``resources/gui/`` if missing."""
    gui_dir.mkdir(parents=True, exist_ok=True)
    default_png = gui_dir / "longhorn_orb.png"
    if not default_png.exists():
        try:
            create_longhorn_orb_pixmap(64).save(str(default_png), "PNG")
        except Exception:
            pass
