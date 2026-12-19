"""Frameless dark Spectrum splash shown immediately on boot."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from config import APP_VERSION
from ui.theme import APP_NAME, APP_SUBTITLE


class SplashScreen(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.SplashScreen
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setFixedSize(460, 240)
        self.setObjectName("tubedeskSplash")
        self.setStyleSheet(
            """
            QWidget#tubedeskSplash {
                background-color: #1d1d1d;
                border: 1px solid #3e3e3e;
            }
            QLabel#splashBrand {
                color: #f5f5f5;
                font-size: 26px;
                font-weight: 700;
            }
            QLabel#splashSub {
                color: #b1b1b1;
                font-size: 12px;
            }
            QLabel#splashStatus {
                color: #1473e6;
                font-size: 12px;
                font-weight: 600;
            }
            QLabel#splashVersion {
                color: #6e6e6e;
                font-size: 11px;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 24)
        layout.setSpacing(6)

        brand = QLabel(APP_NAME)
        brand.setObjectName("splashBrand")
        sub = QLabel(APP_SUBTITLE)
        sub.setObjectName("splashSub")
        self.lbl_status = QLabel("Starting TubeDesk…")
        self.lbl_status.setObjectName("splashStatus")
        version = QLabel(f"Version {APP_VERSION}")
        version.setObjectName("splashVersion")

        layout.addWidget(brand)
        layout.addWidget(sub)
        layout.addStretch(1)
        layout.addWidget(self.lbl_status)
        layout.addWidget(version)

        self._center()

    def _center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(
            geo.center().x() - self.width() // 2,
            geo.center().y() - self.height() // 2,
        )

    def set_status(self, text: str) -> None:
        self.lbl_status.setText(text)
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QPen(QColor("#1473e6"), 3))
        painter.drawLine(0, self.height() - 3, self.width(), self.height() - 3)
        painter.end()

    def finish(self) -> None:
        self.close()
