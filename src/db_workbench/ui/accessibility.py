"""Small accessibility helpers for Qt widgets."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget


def describe_widget(widget: QWidget, accessible_name: str, description: str) -> None:
    """Set consistent accessible metadata and a fallback tooltip."""

    widget.setAccessibleName(accessible_name)
    widget.setAccessibleDescription(description)
    if not widget.toolTip():
        widget.setToolTip(description)
