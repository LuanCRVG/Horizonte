"""Confirmações com botões em português, independentes do idioma do Windows."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox


def question(parent, title, text, *, allow_cancel=False):
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Icon.Question)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    buttons = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    if allow_cancel:
        buttons |= QMessageBox.StandardButton.Cancel
    box.setStandardButtons(buttons)
    box.button(QMessageBox.StandardButton.Yes).setText('Sim')
    box.button(QMessageBox.StandardButton.No).setText('Não')
    default = QMessageBox.StandardButton.Cancel if allow_cancel else QMessageBox.StandardButton.No
    if allow_cancel:
        box.button(QMessageBox.StandardButton.Cancel).setText('Cancelar')
    box.setDefaultButton(default)
    box.setEscapeButton(default)
    result = box.exec()
    if result == QMessageBox.StandardButton.Yes:
        return True
    if result == QMessageBox.StandardButton.No:
        return False
    return None
