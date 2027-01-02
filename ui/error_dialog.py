"""Shared PyQt6 dialog helper for showing calm, zero-jargon HumanError popups."""

from __future__ import annotations

from typing import Any, Optional

from PyQt6.QtWidgets import QMessageBox, QWidget

from core.error_humanizer import HumanError, humanize_error


def show_human_error(
    parent: Optional[QWidget],
    exc_or_msg: Any,
    *,
    context: str = "",
    item_label: str = "",
) -> HumanError:
    """Display a plain-English warning dialog with optional expandable technical details."""
    he = humanize_error(exc_or_msg, context=context)
    body = f"{item_label}\n\n{he.format_dialog_body()}" if item_label else he.format_dialog_body()
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        he.title,
        body,
        QMessageBox.StandardButton.Ok,
        parent,
    )
    if he.technical_detail:
        box.setDetailedText(he.technical_detail)
    box.exec()
    return he
