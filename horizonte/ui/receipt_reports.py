"""Relatório de títulos pagos, filtrável por existência de imagens."""
from pathlib import Path
import sqlite3
from PySide6.QtCore import QDate,Qt
from PySide6.QtWidgets import QCheckBox,QFileDialog,QGridLayout,QHBoxLayout,QLineEdit,QMessageBox,QVBoxLayout,QWidget
from horizonte.ui.privacy import brl
from horizonte.services.receipts import ReceiptService
from horizonte.services.reports import ReportFilters,ReportService
from horizonte.ui.category_appearance import add_category_item,decorate_categories
from horizonte.ui.widgets import ReadableComboBox,button,date_edit,date_text,display_date,fill_table,label,selected_id,table


class ReceiptReportPanel(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.service=ReportService(window.service.db);self.snapshot=None
        layout=QVBoxLayout(self);layout.setContentsMargins(0,14,0,0);layout.setSpacing(14)
        note=label('Contas já pagas, discriminadas por pagamento. Anexar fotos é opcional. Clique duas vezes em uma linha para consultar ou adicionar comprovantes.','hint');note.setWordWrap(True);layout.addWidget(note)
        filters=QGridLayout();self.start,self.end=date_edit(window.period()[0]),date_edit(window.period()[1])
        self.account,self.category,self.photos=ReadableComboBox(),ReadableComboBox(),ReadableComboBox()
        for text,key in [('Todas · com e sem foto','all'),('Títulos pagos com foto','with'),('Títulos pagos sem foto','without')]:self.photos.addItem(text,key)
        filters.addWidget(label('Pagamento de'),0,0);filters.addWidget(self.start,0,1);filters.addWidget(label('até'),0,2);filters.addWidget(self.end,0,3)
        filters.addWidget(self.photos,1,0,1,2);filters.addWidget(self.account,1,2);filters.addWidget(self.category,1,3)
        for index in range(4):filters.setColumnStretch(index,1)
        layout.addLayout(filters);self.search=QLineEdit();self.search.setPlaceholderText('Buscar descrição ou observação…');layout.addWidget(self.search)
        layout.addWidget(button('Gerar relatório de pagamentos',self.apply,True));self.applied=label('','subtitle');self.applied.setWordWrap(True);layout.addWidget(self.applied)
        self.total=label('','hint');self.total.setWordWrap(True);layout.addWidget(self.total)
        export=QHBoxLayout();self.include=QCheckBox('Incluir fotos dos comprovantes no PDF');self.include.setChecked(True);layout.addWidget(self.include)
        self.pdf=button('Exportar PDF',lambda:self.export('pdf'));self.csv=button('Exportar CSV',lambda:self.export('csv'))
        export.addWidget(self.pdf);export.addWidget(self.csv);export.addStretch();layout.addLayout(export)
        self.table=table(['PAGAMENTO','DESCRIÇÃO','CATEGORIA','CONTA','VALOR PAGO','COMPROVANTES']);self.table.setMinimumHeight(300)
        self.table.cellDoubleClicked.connect(lambda *_:self.open_receipts());layout.addWidget(self.table)
        self.open_button=button('Consultar / adicionar comprovantes…',self.open_receipts);layout.addWidget(self.open_button)
        note=label('O total soma somente as contas pagas dos filtros acima. O PDF com fotos acrescenta uma página por imagem, identificando conta, data e valor. O CSV informa a quantidade de fotos e não contém imagens.','subtitle');note.setWordWrap(True);layout.addWidget(note);layout.addStretch()
        for combo in (self.account,self.category,self.photos):combo.currentIndexChanged.connect(self.invalidate)
        self.start.dateChanged.connect(self.invalidate);self.end.dateChanged.connect(self.invalidate);self.search.textChanged.connect(self.invalidate)
        self.invalidate()

    def invalidate(self,*_):
        self.pdf.setEnabled(False);self.csv.setEnabled(False);self.open_button.setEnabled(False)
        self.applied.setText('Gere o relatório para atualizar os títulos pagos e os totais.')

    def month_changed(self):
        start,end=self.window.period();self.start.setDate(QDate.fromString(start,'yyyy-MM-dd'));self.end.setDate(QDate.fromString(end,'yyyy-MM-dd'))

    def refresh(self):
        for combo,records,title in ((self.account,self.window.service.accounts(),'Todas as contas'),(self.category,self.window.service.categories(kind='expense'),'Todas as categorias')):
            selected=combo.currentData();combo.blockSignals(True);combo.clear();combo.addItem(title,None)
            for row in records:
                text=row['name']+(' (arquivada)' if row['archived'] else '')
                if combo is self.category:add_category_item(combo,row,text)
                else:combo.addItem(text,row['id'])
            combo.setCurrentIndex(max(0,combo.findData(selected)));combo.blockSignals(False)
        self.apply()

    def apply(self):
        try:
            snapshot=self.service.build(ReportFilters(date_text(self.start),date_text(self.end),account_id=self.account.currentData(),category_id=self.category.currentData(),status='paid',basis='movement',query=self.search.text(),kind='expense',receipts=self.photos.currentData()))
            self.snapshot=snapshot;count=sum(len(r['receipts']) for r in snapshot.rows)
            self.applied.setText(snapshot.description)
            self.total.setText(f"{len(snapshot.rows)} título(s) pago(s) · Total pago: {brl(snapshot.totals['expense_paid'])} · {count} foto(s) de comprovantes")
            fill_table(self.table,[(r['id'],[display_date(r['paid_date']),r['description'],r['category_name'],r['account_name'],brl(r['amount_cents']),f"{len(r['receipts'])} foto(s)" if r['receipts'] else 'Sem foto']) for r in snapshot.rows])
            decorate_categories(self.table,snapshot.rows,self.window.service.categories(),2)
            self.pdf.setEnabled(True);self.csv.setEnabled(True);self.open_button.setEnabled(bool(snapshot.rows))
        except (ValueError,sqlite3.Error) as exc:
            self.invalidate();from horizonte.ui.dialogs import error_message
            error_message(self,exc)

    def open_receipts(self):
        ident=selected_id(self.table)
        if ident is None:
            QMessageBox.information(self,'Selecione um pagamento','Selecione uma conta paga na tabela para consultar ou adicionar as fotos.');return
        from horizonte.ui.receipts import ReceiptManager
        from horizonte.ui.dialogs import error_message
        try:
            dialog=ReceiptManager(self.window.service,self.window.service.entry(ident),self);dialog.exec()
            if dialog.changed:self.window.refresh()
        except (ValueError,sqlite3.Error,OSError) as exc:error_message(self,exc)

    def export(self,extension):
        if self.snapshot is None or not self.pdf.isEnabled():return
        path,_=QFileDialog.getSaveFileName(self,'Exportar pagamentos e comprovantes',f'Horizonte-pagamentos-{self.snapshot.filters.start}-{self.snapshot.filters.end}.{extension}',f'Relatório (*.{extension})')
        if not path:return
        path=Path(path)
        if path.suffix.lower()!='.'+extension:path=path.with_name(path.name+'.'+extension)
        try:
            from horizonte.exporting import export_csv,export_pdf
            if extension=='pdf':export_pdf(self.snapshot,path,receipts=ReceiptService(self.window.service.db).collect(self.snapshot.rows) if self.include.isChecked() else ())
            else:export_csv(self.snapshot,path)
            QMessageBox.information(self,'Relatório exportado','Relatório de pagamentos concluído:\n'+str(path))
        except (ValueError,OSError,sqlite3.Error) as exc:
            from horizonte.ui.dialogs import error_message
            error_message(self,exc)
