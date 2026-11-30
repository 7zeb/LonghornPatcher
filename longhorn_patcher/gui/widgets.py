"""Custom Plex-themed widgets inspired by Windows Longhorn Milestone 6 / early Milestone 7."""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .theme import create_longhorn_orb_pixmap


class PlexTitleBar(QWidget):
    """Custom Longhorn M6/M7 glossy Plex title bar with window drag & caption controls."""

    def __init__(self, title: str, icon_pixmap: QPixmap | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(32)
        self._drag_offset: QPoint | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 6, 2)
        layout.setSpacing(6)

        self.icon_label = QLabel()
        self.icon_label.setPixmap((icon_pixmap or create_longhorn_orb_pixmap(20)).scaled(
            20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        ))
        self.icon_label.setFixedSize(20, 20)
        layout.addWidget(self.icon_label)

        self.title_label = QLabel(title)
        font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        self.title_label.setFont(font)
        self.title_label.setStyleSheet("color: #FFFFFF; background: transparent;")
        layout.addWidget(self.title_label)
        layout.addStretch(1)

        btn_style_normal = """
            QPushButton {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255,255,255,105),
                    stop:0.5 rgba(120,175,245,95),
                    stop:1 rgba(32,82,158,150)
                );
                border: 1px solid rgba(255,255,255,140);
                border-radius: 3px;
                color: #FFFFFF;
                font-weight: bold;
                font-size: 9pt;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255,255,255,175),
                    stop:1 rgba(90,160,245,190)
                );
            }
        """
        btn_style_close = """
            QPushButton {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255,170,170,180),
                    stop:0.5 rgba(215,65,65,200),
                    stop:1 rgba(155,25,25,220)
                );
                border: 1px solid rgba(255,225,225,180);
                border-radius: 3px;
                color: #FFFFFF;
                font-weight: bold;
                font-size: 9pt;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #FF9E9E,
                    stop:0.5 #EC4444,
                    stop:1 #BD1E1E
                );
            }
        """

        self.min_btn = QPushButton("—")
        self.min_btn.setFixedSize(24, 20)
        self.min_btn.setStyleSheet(btn_style_normal)
        self.min_btn.setToolTip("Minimize")
        self.min_btn.clicked.connect(self._on_minimize)

        self.max_btn = QPushButton("□")
        self.max_btn.setFixedSize(24, 20)
        self.max_btn.setStyleSheet(btn_style_normal)
        self.max_btn.setToolTip("Maximize / Restore")
        self.max_btn.clicked.connect(self._on_toggle_maximize)

        self.close_btn = QPushButton("✕")
        self.close_btn.setFixedSize(28, 20)
        self.close_btn.setStyleSheet(btn_style_close)
        self.close_btn.setToolTip("Close")
        self.close_btn.clicked.connect(self._on_close)

        layout.addWidget(self.min_btn)
        layout.addWidget(self.max_btn)
        layout.addWidget(self.close_btn)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        rect = self.rect()

        # Classic M6/M7 Plex glossy blue titlebar gradient
        grad = QLinearGradient(0, 0, 0, rect.height())
        grad.setColorAt(0.0, QColor("#5D9CEB"))
        grad.setColorAt(0.14, QColor("#3674CE"))
        grad.setColorAt(0.49, QColor("#245BB5"))
        grad.setColorAt(0.51, QColor("#1B4C9E"))
        grad.setColorAt(1.0, QColor("#2967C4"))
        painter.fillRect(rect, grad)

        # Top glass highlight strip
        highlight = QLinearGradient(0, 0, 0, rect.height() * 0.45)
        highlight.setColorAt(0.0, QColor(255, 255, 255, 110))
        highlight.setColorAt(1.0, QColor(255, 255, 255, 10))
        painter.fillRect(0, 0, rect.width(), int(rect.height() * 0.45), highlight)

        # Bottom crisp separator
        painter.setPen(QColor("#133775"))
        painter.drawLine(0, rect.height() - 1, rect.width(), rect.height() - 1)
        painter.end()

    def _on_minimize(self) -> None:
        win = self.window()
        if win:
            win.showMinimized()

    def _on_toggle_maximize(self) -> None:
        win = self.window()
        if not win:
            return
        if win.isMaximized():
            win.showNormal()
        else:
            win.showMaximized()

    def _on_close(self) -> None:
        win = self.window()
        if win:
            win.close()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win and not win.isMaximized():
                self._drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            win = self.window()
            if win and not win.isMaximized():
                win.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_toggle_maximize()
        super().mouseDoubleClickEvent(event)


class PlexSidebarPanel(QWidget):
    """Longhorn M6/M7 blue Plex Task Pane background panel."""

    def __init__(self, gui_dir: Path | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._custom_bg: QPixmap | None = None
        if gui_dir is not None:
            for name in ("sidebar_bg.png", "wallpaper.png"):
                candidate = gui_dir / name
                if candidate.is_file():
                    pm = QPixmap(str(candidate))
                    if not pm.isNull():
                        self._custom_bg = pm
                        break

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        rect = self.rect()

        if self._custom_bg is not None:
            scaled = self._custom_bg.scaled(
                rect.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(0, 0, scaled)
        else:
            grad = QLinearGradient(0, 0, 0, rect.height())
            grad.setColorAt(0.0, QColor("#6798DE"))
            grad.setColorAt(0.35, QColor("#4174C2"))
            grad.setColorAt(0.75, QColor("#28559F"))
            grad.setColorAt(1.0, QColor("#1B3E7A"))
            painter.fillRect(rect, grad)

            # Subtle signature Longhorn Plex light orb bloom
            bloom = QRadialGradient(rect.width() * 0.25, rect.height() * 0.15, rect.width() * 1.1)
            bloom.setColorAt(0.0, QColor(255, 255, 255, 48))
            bloom.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillRect(rect, bloom)

        # Right divider line
        painter.setPen(QColor("#1A4384"))
        painter.drawLine(rect.width() - 1, 0, rect.width() - 1, rect.height())
        painter.end()


class PlexTaskCard(QFrame):
    """Rounded Longhorn Task Pane card with a Plex blue header bar."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("class", "SidebarCard")
        self.setObjectName("SidebarCard")
        self.setStyleSheet(
            "QFrame#SidebarCard { background-color: #ECF3FC; border: 1px solid #FFFFFF; border-radius: 6px; }"
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame()
        header.setFixedHeight(24)
        header.setObjectName("SidebarCardHeader")
        header.setStyleSheet(
            """
            QFrame#SidebarCardHeader {
                background-color: qlineargradient(
                    x1:0, y1:0, x2:0, y2:1,
                    stop:0 #6298E3, stop:0.48 #3C73C7, stop:0.52 #2E64B5, stop:1 #2555A0
                );
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
                border-bottom: 1px solid #1E4785;
            }
            """
        )
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(8, 2, 8, 2)
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("color: #FFFFFF; font-weight: 700; font-size: 8.5pt; background: transparent;")
        h_layout.addWidget(title_lbl)
        outer.addWidget(header)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(8, 7, 8, 8)
        self.body_layout.setSpacing(4)
        outer.addWidget(self.body)


class LonghornAnalogClock(QWidget):
    """Iconic Longhorn M6/M7 Sidebar analog clock widget."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(96, 96)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(1000)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        now = datetime.now()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        side = min(self.width(), self.height())
        cx, cy = self.width() / 2.0, self.height() / 2.0
        radius = side * 0.44

        # Metallic outer bezel
        bezel_grad = QLinearGradient(0, cy - radius, 0, cy + radius)
        bezel_grad.setColorAt(0.0, QColor("#EBF4FF"))
        bezel_grad.setColorAt(0.5, QColor("#7EA9E3"))
        bezel_grad.setColorAt(1.0, QColor("#1D4482"))
        painter.setBrush(bezel_grad)
        painter.setPen(QPen(QColor("#143263"), 1.5))
        painter.drawEllipse(QRectF(cx - radius - 3, cy - radius - 3, (radius + 3) * 2, (radius + 3) * 2))

        # Clock face
        face_grad = QRadialGradient(cx, cy - radius * 0.25, radius * 1.2)
        face_grad.setColorAt(0.0, QColor("#FFFFFF"))
        face_grad.setColorAt(0.8, QColor("#DCEAFD"))
        face_grad.setColorAt(1.0, QColor("#B4CEF2"))
        painter.setBrush(face_grad)
        painter.setPen(QPen(QColor("#3E6CB0"), 1.0))
        painter.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))

        # Hour ticks
        for hour in range(12):
            angle = math.radians(hour * 30 - 90)
            inner = radius * (0.76 if hour % 3 == 0 else 0.84)
            outer = radius * 0.93
            painter.setPen(QPen(QColor("#204986"), 1.8 if hour % 3 == 0 else 1.0))
            painter.drawLine(
                int(cx + math.cos(angle) * inner),
                int(cy + math.sin(angle) * inner),
                int(cx + math.cos(angle) * outer),
                int(cy + math.sin(angle) * outer),
            )

        # Hour hand
        hr_angle = math.radians(((now.hour % 12) + now.minute / 60.0) * 30.0 - 90.0)
        painter.setPen(QPen(QColor("#15356B"), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            int(cx),
            int(cy),
            int(cx + math.cos(hr_angle) * radius * 0.50),
            int(cy + math.sin(hr_angle) * radius * 0.50),
        )

        # Minute hand
        min_angle = math.radians((now.minute + now.second / 60.0) * 6.0 - 90.0)
        painter.setPen(QPen(QColor("#2459A6"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            int(cx),
            int(cy),
            int(cx + math.cos(min_angle) * radius * 0.72),
            int(cy + math.sin(min_angle) * radius * 0.72),
        )

        # Second hand
        sec_angle = math.radians(now.second * 6.0 - 90.0)
        painter.setPen(QPen(QColor("#C7382B"), 1.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(
            int(cx),
            int(cy),
            int(cx + math.cos(sec_angle) * radius * 0.80),
            int(cy + math.sin(sec_angle) * radius * 0.80),
        )

        # Center hub
        painter.setBrush(QColor("#19407D"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(cx - 2.5, cy - 2.5, 5, 5))

        # Top glass reflection arc
        sheen = QLinearGradient(0, cy - radius, 0, cy)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 115))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(sheen)
        painter.drawEllipse(QRectF(cx - radius * 0.72, cy - radius * 0.88, radius * 1.44, radius * 0.78))

        painter.end()
