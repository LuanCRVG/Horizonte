"""Seleção opcional na baixa e gerenciamento das cópias locais de comprovantes."""
from io import BytesIO
from pathlib import Path
import sqlite3
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog,QDialogButtonBox,QFileDialog,QHBoxLayout,QLabel,QListWidget,QScrollArea,QVBoxLayout,QWidget
from horizonte.services.receipts import ReceiptService,prepare_image,oriented_image,MAX_FILES
from horizonte.ui.widgets import button,label
from horizonte.ui.confirmations import question
from horizonte.ui.privacy import active as private_active


IMAGE_FILTER='Imagens de comprovantes (*.jpg *.jpeg *.png *.webp)'


def pixmap(content):
    if private_active():
        result=QPixmap(540,220);result.fill(Qt.GlobalColor.transparent);return result
    image=oriented_image(content);stream=BytesIO();image.save(stream,format='PNG')
    result=QPixmap();result.loadFromData(stream.getvalue());return result


def show_error(parent,error):
    from horizonte.ui.dialogs import error_message
    error_message(parent,error)


class ReceiptPicker(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.images=[]
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(8)
        note=label('Comprovantes (opcional)','eyebrow');layout.addWidget(note)
        bar=QHBoxLayout();bar.addWidget(button('+ Adicionar fotos',self.choose));bar.addWidget(button('Retirar da seleção',self.remove));bar.addStretch();layout.addLayout(bar)
        self.files=QListWidget();self.files.setMaximumHeight(85);self.files.setAccessibleName('Fotos selecionadas para o pagamento');layout.addWidget(self.files)
        hint=label('JPG, PNG ou WebP. Até 15 MB por imagem e 20 imagens por conta. As cópias ficam no banco e nos backups.','subtitle');hint.setWordWrap(True);layout.addWidget(hint)

    def add_files(self,paths):
        prepared=[prepare_image(p) for p in paths]
        unique={img.sha256:img for img in self.images}
        unique.update({img.sha256:img for img in prepared})
        if len(unique)>MAX_FILES:raise ValueError('Selecione até 20 imagens por conta.')
        self.images=list(unique.values());self.files.clear()
        self.files.addItems([img.filename for img in self.images])

    def choose(self):
        paths,_=QFileDialog.getOpenFileNames(self,'Selecionar fotos dos comprovantes','',IMAGE_FILTER)
        if paths:
            try:self.add_files(paths)
            except (ValueError,OSError,sqlite3.Error) as exc:show_error(self,exc)

    def remove(self):
        row=self.files.currentRow()
        if row>=0:self.images.pop(row);self.files.takeItem(row)


class ReceiptViewer(QDialog):
    def __init__(self,receipt,parent=None):
        super().__init__(parent);self.setWindowTitle(receipt['filename']);self.resize(850,720)
        self.original=pixmap(receipt['content']);self.scale=1.0
        layout=QVBoxLayout(self);bar=QHBoxLayout()
        for text,fn in [('Ajustar à janela',self.fit),('− Zoom',lambda:self.zoom(.8)),('+ Zoom',lambda:self.zoom(1.25))]:bar.addWidget(button(text,fn))
        bar.addStretch();layout.addLayout(bar)
        self.scroll=QScrollArea();self.picture=QLabel();self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.picture);layout.addWidget(self.scroll,1)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);close.button(QDialogButtonBox.StandardButton.Close).setText('Fechar');close.rejected.connect(self.reject);layout.addWidget(close)

    def showEvent(self,event):super().showEvent(event);self.fit()

    def fit(self):
        self.scale=min((self.scroll.viewport().width()-12)/self.original.width(),(self.scroll.viewport().height()-12)/self.original.height(),1);self.render()

    def zoom(self,factor):self.scale=max(.05,min(4,self.scale*factor));self.render()

    def render(self):
        size=self.original.size()*self.scale
        self.picture.setPixmap(self.original.scaled(size,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation));self.picture.resize(size)


class ReceiptManager(QDialog):
    def __init__(self,finance,row,parent=None):
        super().__init__(parent);self.finance,self.entry=finance,dict(row);self.service=ReceiptService(finance.db);self.changed=False
        self.setWindowTitle('Comprovantes da conta paga');self.resize(640,590)
        layout=QVBoxLayout(self);title=label(row['description'],'section');title.setWordWrap(True);layout.addWidget(title)
        note=label('Adicione ou consulte as fotos deste pagamento. Alterações nos comprovantes não mudam o valor nem dão baixa novamente.','subtitle');note.setWordWrap(True);layout.addWidget(note)
        self.files=QListWidget();self.files.setMaximumHeight(140);self.files.setAccessibleName('Comprovantes guardados');layout.addWidget(self.files)
        self.preview=QLabel('Nenhum comprovante nesta conta.');self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter);self.preview.setMinimumHeight(180);layout.addWidget(self.preview,1)
        bar=QHBoxLayout();self.add_button=button('+ Adicionar fotos',self.choose,True);bar.addWidget(self.add_button)
        self.view_button=button('Ampliar',self.view);self.remove_button=button('Remover foto',self.remove)
        bar.addWidget(self.view_button);bar.addWidget(self.remove_button);layout.addLayout(bar)
        hint=label('JPG, PNG ou WebP · até 15 MB por imagem · cópias incluídas nos backups.','subtitle');hint.setWordWrap(True);layout.addWidget(hint)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);close.button(QDialogButtonBox.StandardButton.Close).setText('Fechar');close.rejected.connect(self.reject);layout.addWidget(close)
        self.files.currentRowChanged.connect(self.select);self.files.itemDoubleClicked.connect(lambda *_:self.view());self.refresh()

    def refresh(self):
        self.rows=self.service.list(self.entry['id']);self.files.clear()
        self.files.addItems([r['filename']+' · '+str(max(1,r['size']//1024))+' KB' for r in self.rows])
        self.files.setCurrentRow(0 if self.rows else -1);self.select(self.files.currentRow())
        current=self.finance.entry(self.entry['id']);self.add_button.setEnabled(current['status']=='paid' and current['kind']=='expense')

    def select(self,index):
        exists=0<=index<len(self.rows);self.view_button.setEnabled(exists);self.remove_button.setEnabled(exists)
        self.preview.clear()
        if private_active():
            self.preview.setText('Comprovante oculto no modo privado.');self.view_button.setEnabled(False);return
        if exists:
            try:
                image=pixmap(self.service.get(self.rows[index]['id'])['content'])
                self.preview.setPixmap(image.scaled(540,220,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            except (ValueError,OSError,sqlite3.Error) as exc:show_error(self,exc)
        else:self.preview.setText('Nenhum comprovante nesta conta.')

    def add_files(self,paths):
        images=[prepare_image(p) for p in paths]
        added=self.service.add(self.entry['id'],images);self.changed|=bool(added);self.refresh();return added

    def choose(self):
        paths,_=QFileDialog.getOpenFileNames(self,'Adicionar fotos dos comprovantes','',IMAGE_FILTER)
        if paths:
            try:self.add_files(paths)
            except (ValueError,OSError,sqlite3.Error) as exc:show_error(self,exc)

    def view(self):
        index=self.files.currentRow()
        if index>=0:
            try:ReceiptViewer(self.service.get(self.rows[index]['id']),self).exec()
            except (ValueError,OSError,sqlite3.Error) as exc:show_error(self,exc)

    def remove(self):
        index=self.files.currentRow()
        if index>=0 and question(self,'Remover comprovante','Deseja remover somente esta foto do pagamento? O lançamento e a imagem original no seu computador serão preservados.') is True:
            try:self.service.remove(self.rows[index]['id']);self.changed=True;self.refresh()
            except (ValueError,OSError,sqlite3.Error) as exc:show_error(self,exc)

    def reject(self):self.done(QDialog.DialogCode.Accepted if self.changed else QDialog.DialogCode.Rejected)
