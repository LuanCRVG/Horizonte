"""Aviso de atualização com consulta diária pública e instalação por escolha do usuário."""
from datetime import date
import queue,threading
from PySide6.QtCore import QObject,QTimer,Signal,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QCheckBox
from horizonte.services.updates import DEFAULT_REPOSITORY,fetch_release,repository
from horizonte.ui.widgets import button,label,card
from horizonte.ui.confirmations import question


class UpdateController(QObject):
    changed=Signal()
    def __init__(self,window):
        super().__init__(window);self.window=window;self.db=window.service.db;self.result=None;self.busy=False;self.message='Consulte as versões publicadas no GitHub.'
        self.queue=queue.SimpleQueue();self.timer=QTimer(self);self.timer.setInterval(200);self.timer.timeout.connect(self.poll)
        self.banner=QWidget();layout=QHBoxLayout(self.banner);layout.setContentsMargins(12,8,12,8)
        self.text=label('','hint');self.text.setWordWrap(True);layout.addWidget(self.text,1);layout.addWidget(button('Ver atualização',self.open_release,True));self.banner.hide()

    def repo(self):return repository(self.db.get_setting('update_repository',DEFAULT_REPOSITORY))

    def start_automatic(self):
        if self.window.demo or self.db.get_setting('update_auto','1')!='1':return
        try:repo=self.repo()
        except ValueError:return
        stamp=date.today().isoformat()+'|'+repo
        if self.db.get_setting('update_checked')==stamp:return
        self.check()

    def check(self):
        if self.busy:return
        try:self.request_repo=self.repo()
        except ValueError as exc:self.message=str(exc);self.changed.emit();return
        self.busy=True;self.message='Consultando a última release pública…';self.changed.emit();self.timer.start()
        destination=self.queue;repo=self.request_repo
        def run():
            try:destination.put((True,fetch_release(repo)))
            except Exception as exc:destination.put((False,str(exc) if isinstance(exc,ValueError) else 'A consulta não pôde ser concluída. Tente novamente mais tarde.'))
        threading.Thread(target=run,daemon=True).start()

    def poll(self):
        try:ok,result=self.queue.get_nowait()
        except queue.Empty:return
        self.timer.stop();self.busy=False
        try:current_repo=self.repo()
        except ValueError:current_repo=None
        if self.request_repo!=current_repo:self.changed.emit();return
        self.message=result['message'] if ok else result
        if ok:
            self.db.set_setting('update_checked',date.today().isoformat()+'|'+self.request_repo)
            self.result=result;self.banner.setVisible(result['available']);self.text.setText(self.message)
        self.changed.emit()

    def open_release(self):
        if self.result and self.result.get('available'):QDesktopServices.openUrl(QUrl(self.result['url']))


class UpdateSettings(QWidget):
    def __init__(self,window):
        super().__init__();self.controller=window.updates;self.db=window.service.db
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        box,body=card('Atualizações do Horizonte')
        note=label('Consulta apenas a última release pública no GitHub. Nenhum dado financeiro, comprovante ou credencial é enviado. O aviso abre a página oficial; você escolhe baixar e instalar.','subtitle');note.setWordWrap(True);body.addWidget(note)
        self.source=QLineEdit(self.db.get_setting('update_repository',DEFAULT_REPOSITORY));self.source.setMaxLength(150);body.addWidget(self.source)
        self.auto=QCheckBox('Verificar automaticamente ao abrir, no máximo uma vez por dia');self.auto.setChecked(self.db.get_setting('update_auto','1')=='1');body.addWidget(self.auto)
        bar=QHBoxLayout();bar.addWidget(button('Salvar preferências',self.save));self.check_button=button('Verificar agora',self.controller.check,True);bar.addWidget(self.check_button);bar.addStretch();body.addLayout(bar)
        self.status=label('','subtitle');self.status.setWordWrap(True);body.addWidget(self.status);layout.addWidget(box)
        self.controller.changed.connect(self.refresh);self.refresh()

    def refresh(self):self.status.setText(self.controller.message);self.check_button.setEnabled(not self.controller.busy)

    def save(self):
        try:repo=repository(self.source.text())
        except ValueError as exc:self.status.setText(str(exc));return
        try:old_repo=self.controller.repo()
        except ValueError:old_repo=None
        if repo!=old_repo and question(self,'Alterar fonte de atualizações','Confiar nas versões publicadas em https://github.com/'+repo+'? Essa escolha muda quem publica os instaladores indicados pelo aplicativo.') is not True:return
        self.db.set_setting('update_repository',repo);self.db.set_setting('update_auto','1' if self.auto.isChecked() else '0');self.source.setText(repo)
        self.controller.result=None;self.controller.banner.hide();self.status.setText('Preferências de atualização salvas.')
