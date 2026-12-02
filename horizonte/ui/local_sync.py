"""Conexão local aberta pelo usuário, com QR e revogação de aparelhos."""
from io import BytesIO
import time
import qrcode
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QVBoxLayout

from horizonte.local_network import LocalSyncServer
from horizonte.network_addresses import local_lan_addresses
from horizonte.services.local_sync import LocalSyncService
from horizonte.ui.dialogs import error_message
from horizonte.ui.widgets import button, label


class LocalSyncDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.server = None
        self.setWindowTitle('Sincronizar com o celular · Horizonte')
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(label('Seu Horizonte, nos dois aparelhos', 'title'))
        text = label('Abra o Horizonte Android na mesma rede deste computador. A conexão só funciona enquanto esta janela estiver aberta e encerra após 15 minutos.', 'subtitle')
        text.setWordWrap(True)
        layout.addWidget(text)
        self.address = QComboBox()
        addresses = local_lan_addresses()
        for index, address in enumerate(addresses):
            self.address.addItem(address.label + (' · recomendado' if index == 0 else ''), address.address)
        layout.addWidget(label('Endereço deste computador na rede', 'hint'))
        layout.addWidget(self.address)
        self.qr = QLabel()
        self.qr.setFixedSize(290, 290)
        self.qr.setStyleSheet('background:white; padding:8px; border-radius:12px;')
        from PySide6.QtCore import Qt
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setText('O QR Code aparecerá aqui')
        row = QHBoxLayout()
        row.addStretch(); row.addWidget(self.qr); row.addStretch()
        layout.addLayout(row)
        self.status = label('A conexão está fechada.', 'subtitle')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.prepare = button('Preparar conexão', self.start, True)
        self.copy = button('Copiar código de conexão', self.copy_code)
        self.copy.setEnabled(False)
        row = QHBoxLayout()
        row.addWidget(self.prepare); row.addWidget(self.copy)
        layout.addLayout(row)
        self.devices_layout = QVBoxLayout()
        layout.addLayout(self.devices_layout)
        self.refresh_devices()
        note = label('No primeiro uso, leia o QR Code pelo aplicativo Android. Nos demais, abra esta conexão e toque em Sincronizar agora no celular. Se o Windows perguntar, permita o acesso somente à rede privada de casa.', 'hint')
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(button('Fechar conexão', self.accept))
        self.prepare.setEnabled(bool(addresses))
        if not addresses:
            self.status.setText('Conecte o computador à sua rede de casa para preparar a conexão.')
        self.address.currentIndexChanged.connect(self.show_code)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)

    def start(self):
        try:
            if self.server:
                self.server.close()
            self.server = LocalSyncServer(self.window.service.db.path)
            self.prepare.setText('Gerar novo QR Code')
            self.copy.setEnabled(True)
            self.show_code()
        except (OSError, ValueError) as exc:
            error_message(self, exc)

    def show_code(self):
        if not self.server:
            return
        image = qrcode.make(self.server.pairing_code(self.address.currentData()), error_correction=qrcode.constants.ERROR_CORRECT_M)
        output = BytesIO(); image.save(output, format='PNG')
        pixmap = QPixmap.fromImage(QImage.fromData(output.getvalue()))
        from PySide6.QtCore import Qt
        self.qr.setPixmap(pixmap.scaled(270, 270, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))

    def copy_code(self):
        if self.server:
            QApplication.clipboard().setText(self.server.pairing_code(self.address.currentData()))

    def refresh_devices(self):
        while self.devices_layout.count():
            item = self.devices_layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        for device in LocalSyncService(self.window.service.db).devices():
            if device['revoked_at']: continue
            widget = label(device['name'] + ' · aparelho autorizado', 'hint')
            self.devices_layout.addWidget(widget)
            self.devices_layout.addWidget(button('Desvincular ' + device['name'], lambda checked=False, ident=device['id']: self.revoke(ident)))

    def revoke(self, ident):
        LocalSyncService(self.window.service.db).revoke(ident)
        self.refresh_devices()

    def poll(self):
        if not self.server: return
        remaining = max(0, int(self.server.deadline - time.monotonic()))
        self.status.setText(self.server.status + f'\n{self.address.currentText()} · porta {self.server.port} · {remaining // 60:02}:{remaining % 60:02}')
        if self.server.changed.is_set():
            self.server.changed.clear()
            self.refresh_devices()
        if not remaining:
            self.server.close(); self.server = None
            self.copy.setEnabled(False); self.qr.clear()
            self.status.setText('Conexão encerrada. Prepare uma nova conexão quando quiser sincronizar.')

    def done(self, result):
        self.timer.stop()
        if self.server:
            self.server.close(); self.server = None
        self.window.refresh()
        super().done(result)
