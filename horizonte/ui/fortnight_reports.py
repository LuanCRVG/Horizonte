"""Relatório voltado às contas e recebimentos dos dias 15 e 30."""
from pathlib import Path
from datetime import date
import sqlite3
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QFileDialog,QMessageBox
from horizonte.services.fortnight_reports import FortnightReportService
from horizonte.ui.privacy import brl
from horizonte.ui.widgets import ReadableComboBox,Metric,button,card,label,table,fill_table,display_date
from horizonte.ui.dialogs import error_message
from horizonte.ui.category_appearance import decorate_categories


class FortnightReportPanel(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window,self.service=window,FortnightReportService(window.service.db)
        self.snapshot=None;self.sections=[]
        layout=QVBoxLayout(self);layout.setContentsMargins(0,14,0,0);layout.setSpacing(14)
        controls=QGridLayout();self.account=ReadableComboBox();self.period=ReadableComboBox()
        for text,value in [('1ª quinzena · saldo separado',1),('2ª quinzena · saldo separado',2),('Total acumulado · mês completo',0)]:self.period.addItem(text,value)
        self.period.setCurrentIndex(self.period.findData(1 if date.today().day<=15 else 2))
        controls.addWidget(self.account,0,0);controls.addWidget(self.period,0,1)
        controls.addWidget(button('Gerar por quinzena',self.apply,True),0,2)
        controls.setColumnStretch(0,1);controls.setColumnStretch(1,1);layout.addLayout(controls)
        self.applied=label('','subtitle');self.applied.setWordWrap(True);layout.addWidget(self.applied)
        self.explanation=label('','hint');self.explanation.setWordWrap(True);layout.addWidget(self.explanation)
        self.metrics_layout=QGridLayout();self.metrics_layout.setSpacing(12)
        self.metrics=[Metric('A RECEBER','Pendências até o fim da seleção','positive'),Metric('A PAGAR','Pendências até o fim da seleção','negative'),Metric('SOBRA APÓS AS PENDÊNCIAS','A receber − a pagar')]
        self.metric_columns=0;self.arrange(3);layout.addLayout(self.metrics_layout)
        exports=QHBoxLayout();self.csv=button('Exportar CSV',lambda:self.export('csv'));self.pdf=button('Exportar PDF',lambda:self.export('pdf'))
        exports.addWidget(self.csv);exports.addWidget(self.pdf);exports.addStretch();layout.addLayout(exports)
        for number in (1,2):
            box,body=card()
            title=label('','section');summary=label('','hint');summary.setWordWrap(True)
            detail=table(['VENCIMENTO','DESCRIÇÃO','TIPO','CATEGORIA','CONTA','SITUAÇÃO','VALOR','PENDENTE'])
            detail.setMinimumHeight(225)
            carry_title=label('Pendências anteriores consideradas no cálculo','section')
            carry=table(['VENCIMENTO','DESCRIÇÃO','TIPO','CONTA','PENDENTE']);carry.setFixedHeight(150)
            calculation=label('','subtitle');calculation.setWordWrap(True)
            for widget in (title,summary,detail,carry_title,carry,calculation):body.addWidget(widget)
            self.sections.append(dict(box=box,title=title,summary=summary,table=detail,carry_title=carry_title,carry=carry,calculation=calculation))
            layout.addWidget(box)
        note=label('As quinzenas agrupam os lançamentos pelo vencimento: dias 1 a 15 e 16 ao último dia do mês. O destaque mostra a receber menos a pagar; o resultado completo inclui recebidos e pagos. Para consultar saldo anterior e pendências acumuladas, escolha Total acumulado.','subtitle')
        note.setWordWrap(True);layout.addWidget(note);layout.addStretch()
        self.account.currentIndexChanged.connect(self.apply);self.period.currentIndexChanged.connect(self.apply)

    def arrange(self,columns):
        if columns==self.metric_columns:return
        for index,metric in enumerate(self.metrics):
            self.metrics_layout.removeWidget(metric);self.metrics_layout.addWidget(metric,index//columns,index%columns)
        for column in range(3):self.metrics_layout.setColumnStretch(column,1 if column<columns else 0)
        self.metric_columns=columns

    def resizeEvent(self,event):
        super().resizeEvent(event);self.arrange(3 if self.width()>=850 else 2)

    def invalidate(self,*_):
        self.csv.setEnabled(False);self.pdf.setEnabled(False)
        self.applied.setText('Seleção alterada. Gere novamente para atualizar os valores e exportar.')
        self.explanation.setText('Os valores abaixo aguardam a geração da seleção atual.')
        for metric in self.metrics:
            metric.value.setText('—');metric.note.setText('Gere novamente para atualizar')
        for section in self.sections:section['box'].hide()

    def refresh(self):
        selected=self.account.currentData()
        if self.account.count()==0:
            saved=self.window.service.db.get_setting('planning_account')
            selected=int(saved) if saved.isdigit() else None
        self.account.blockSignals(True);self.account.clear();self.account.addItem('Todas as contas',None)
        for row in self.window.service.accounts():self.account.addItem(row['name']+(' (arquivada)' if row['archived'] else ''),row['id'])
        self.account.setCurrentIndex(max(0,self.account.findData(selected)));self.account.blockSignals(False)
        self.apply()

    def apply(self):
        try:snapshot=self.service.build(self.window.period()[0],account_id=self.account.currentData(),selected=self.period.currentData())
        except (ValueError,sqlite3.Error) as exc:self.invalidate();error_message(self,exc);return
        self.snapshot=snapshot;t=snapshot.totals
        self.explanation.setText(snapshot.explanation)
        self.applied.setText(snapshot.reference[5:7]+'/'+snapshot.reference[:4]+' · '+snapshot.account_name+' · '+self.period.currentText()+' · '+str(len(snapshot.rows))+' lançamento(s) no período')
        shown=snapshot.result if snapshot.cumulative else snapshot.pending_result
        title=snapshot.result_label if snapshot.cumulative else snapshot.pending_result_label
        self.metrics[0].set_value(snapshot.receivable);self.metrics[1].set_value(snapshot.payable);self.metrics[2].set_value(abs(shown))
        self.metrics[2].heading.setText(title.upper())
        value=self.metrics[2].value;value.setObjectName('negative' if shown<0 else 'metric')
        value.style().unpolish(value);value.style().polish(value)
        for metric in self.metrics[:2]:metric.note.setText('Pendências até o fim do mês, com anteriores' if snapshot.cumulative else f'Somente pendências da {snapshot.selected}ª quinzena')
        self.metrics[2].note.setText('Saldo + pendências até '+display_date(snapshot.sections[-1].end) if snapshot.cumulative else 'A receber − a pagar; somente pendências')
        for ui in self.sections:ui['box'].hide()
        for section in snapshot.sections:
            ui=self.sections[section.number-1];ui['box'].show();v=section.totals
            ui['title'].setText(f'{section.number}ª quinzena · '+display_date(section.start)+' a '+display_date(section.end))
            ui['summary'].setText(f"Receitas cadastradas: {brl(v['income_total'])} · Despesas cadastradas: {brl(v['expense_total'])}\nJá recebido: {brl(v['income_paid'])} · Já pago: {brl(v['expense_paid'])}\nAinda a receber na quinzena: {brl(v['income_pending'])} · Ainda a pagar na quinzena: {brl(v['expense_pending'])}\nResultado completo desta quinzena: {brl(v['remaining'])}")
            fill_table(ui['table'],[(r['id'],[display_date(r['due_date']),r['description'],'Receita' if r['kind']=='income' else 'Despesa',r['category_name'],r['account_name'],('Recebido' if r['kind']=='income' else 'Pago') if r['status']=='paid' else 'Pendente',brl(r['amount_cents']),brl(r['amount_cents'] if r['status']=='pending' else 0)]) for r in section.rows])
            decorate_categories(ui['table'],section.rows,self.window.service.categories(),3)
            fill_table(ui['carry'],[(r['id'],[display_date(r['due_date']),r['description'],'A receber' if r['kind']=='income' else 'A pagar',r['account_name'],brl(r['amount_cents'])]) for r in section.carried])
            ui['carry_title'].setVisible(snapshot.cumulative and bool(section.carried));ui['carry'].setVisible(snapshot.cumulative and bool(section.carried))
            calculation=f"Pendências da {section.number}ª quinzena: a receber {brl(v['income_pending'])} − a pagar {brl(v['expense_pending'])} = {brl(v['income_pending']-v['expense_pending'])}.\nResultado completo: receitas {brl(v['income_total'])} − despesas {brl(v['expense_total'])} = {brl(v['remaining'])}. Recebidos e pagos já estão nesses totais."
            if snapshot.cumulative:calculation+=f"\nSaldo acumulado até {display_date(section.end)}: saldo realizado {brl(section.balance)} + receitas pendentes anteriores {brl(section.carried_income)} − contas pendentes anteriores {brl(section.carried_expense)} + a receber na quinzena {brl(v['income_pending'])} − a pagar na quinzena {brl(v['expense_pending'])} = {brl(section.projected)}."
            ui['calculation'].setText(calculation)
        self.csv.setEnabled(True);self.pdf.setEnabled(True)

    def export(self,extension):
        if self.snapshot is None or not self.csv.isEnabled():return
        scope='total-acumulado' if self.snapshot.cumulative else f'{self.snapshot.selected}-quinzena-separada'
        name=f'Horizonte-quinzenas-{self.snapshot.reference[:7]}-{scope}.{extension}'
        path,_=QFileDialog.getSaveFileName(self,'Exportar planejamento por quinzena',name,f'Relatório (*.{extension})')
        if not path:return
        path=Path(path)
        if path.suffix.lower()!='.'+extension:path=path.with_name(path.name+'.'+extension)
        try:
            from horizonte.fortnight_exporting import export_csv,export_pdf
            (export_pdf if extension=='pdf' else export_csv)(self.snapshot,path)
            QMessageBox.information(self,'Relatório exportado','Planejamento discriminado concluído:\n'+str(path))
        except (ValueError,OSError) as exc:error_message(self,exc)
