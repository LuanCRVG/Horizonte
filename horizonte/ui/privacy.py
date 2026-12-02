"""Máscara visual. Cálculos, dados e exportações usam os valores originais."""
from PySide6.QtWidgets import QApplication, QLineEdit
from horizonte.money import brl as format_brl

MASK='R$ ••••'


def active():
    app=QApplication.instance()
    return bool(app and app.property('horizonte_private'))


def brl(value):
    return MASK if active() else format_brl(value)


def set_private(enabled):
    app=QApplication.instance()
    if app:
        app.setProperty('horizonte_private',bool(enabled))
        from horizonte.ui.widgets import MoneyEdit
        for widget in app.allWidgets():
            if isinstance(widget,MoneyEdit):
                widget.setEchoMode(QLineEdit.EchoMode.Password if enabled else QLineEdit.EchoMode.Normal)
