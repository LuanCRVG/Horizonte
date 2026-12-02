import sqlite3
import uuid
from datetime import date
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox,QHBoxLayout,QLineEdit,QMessageBox,QPlainTextEdit,QVBoxLayout,QWidget
from horizonte.money import cents,number
from horizonte.ui.privacy import brl
from horizonte.services.recurrences import RecurrenceService,RuleValues,month
from horizonte.ui.dialogs import FormDialog,error_message
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.widgets import button,date_edit,date_text,display_date,fill_table,label,selected_id,table,MoneyEdit
from horizonte.ui.confirmations import question
from horizonte.ui.category_appearance import add_category_item


class FutureRuleDialog(FormDialog):
    def __init__(self,service,series_id,parent=None,*,from_month=None,stop=False):
        super().__init__('Encerrar futuras ocorrências' if stop else 'Alterar futuras ocorrências',parent)
        self.service,self.series_id,self.stop,self.request_key=service,series_id,stop,uuid.uuid4().hex
        self.setMinimumWidth(640)
        self.row=service.latest_rule(series_id)
        self.start=date_edit(max(month(date.today().isoformat()),month(from_month or date.today().isoformat())))
        self.start.setDisplayFormat('MM/yyyy')
        self.description=QLineEdit(self.row['description'])
        self.description.setMaxLength(160)
        self.value=MoneyEdit(number(self.row['amount_cents']))
        self.kind,self.account,self.category,self.day=QComboBox(),QComboBox(),QComboBox(),QComboBox()
        self.kind.addItem('Despesa','expense');self.kind.addItem('Receita','income')
        self.kind.setCurrentIndex(self.kind.findData(self.row['kind']))
        for account in service.finance.accounts(False):
            self.account.addItem(account['name'],account['id'])
        self.account.setCurrentIndex(self.account.findData(self.row['account_id']))
        self.kind.currentIndexChanged.connect(self.fill_categories)
        self.fill_categories()
        self.category.setCurrentIndex(self.category.findData(self.row['category_id']))
        for value in range(1,32):
            self.day.addItem(f'Dia {value}',value)
        self.day.addItem('Último dia do mês',0)
        self.day.setCurrentIndex(self.day.findData(self.row['due_day']))
        self.forever=QCheckBox('Sem mês final')
        self.forever.setChecked(self.row['end_month'] is None)
        self.end=date_edit(self.row['end_month'] or date_text(self.start))
        self.end.setDisplayFormat('MM/yyyy')
        self.notes=QPlainTextEdit(self.row['notes']);self.notes.setMaximumHeight(55)
        self.form.addRow('A partir de',self.start)
        for title,w in [('Descrição',self.description),('Tipo',self.kind),('Valor mensal (R$)',self.value),('Conta',self.account),('Categoria',self.category),('Vencimento',self.day),('',self.forever),('Último mês',self.end),('Observações',self.notes)]:
            self.form.addRow(title,w)
            w.setEnabled(not stop)
        self.preview_table=table(['MÊS','ANTES','DEPOIS','TRATAMENTO'])
        self.preview_table.setMinimumHeight(180)
        self.preview_label=label('Gere a prévia antes de confirmar.','hint')
        self.preview_label.setWordWrap(True)
        self.form.addRow(self.preview_label)
        self.form.addRow(button('Ver prévia',self.preview,True))
        self.form.addRow(self.preview_table)
        self.preview_data=None
        self.save_button.setText('Confirmar encerramento' if stop else 'Confirmar futuras')
        self.save_button.setEnabled(False)
        for w in (self.description,self.value):w.textChanged.connect(self.invalidate)
        for w in (self.kind,self.account,self.category,self.day):w.currentIndexChanged.connect(self.invalidate)
        self.start.dateChanged.connect(self.invalidate);self.end.dateChanged.connect(self.invalidate)
        self.forever.toggled.connect(self.invalidate);self.notes.textChanged.connect(self.invalidate)
        self.forever.toggled.connect(lambda:self.end.setEnabled(not self.stop and not self.forever.isChecked()))
        self.end.setEnabled(not stop and not self.forever.isChecked())

    def fill_categories(self,*_):
        self.category.clear()
        for row in self.service.finance.categories(False,self.kind.currentData()):
            add_category_item(self.category,row)

    def invalidate(self,*_):
        self.preview_data=None;self.save_button.setEnabled(False)
        self.preview_label.setText('Os dados mudaram. Atualize a prévia antes de confirmar.')

    def values(self):
        if self.stop:return None
        return RuleValues(self.description.text(),self.kind.currentData(),cents(self.value.text()),self.account.currentData(),self.category.currentData(),self.day.currentData(),self.notes.toPlainText())

    def end_month(self):
        return None if self.forever.isChecked() or self.stop else month(date_text(self.end))

    def preview(self):
        try:
            self.preview_data=self.service.preview(self.series_id,month(date_text(self.start)),self.values(),end_month=self.end_month(),stop=self.stop)
            names={'create':'Criar','update':'Atualizar','cancel':'Cancelar pendência','preserve':'Preservar histórico/exceção','none':'Sem alteração'}
            fill_table(self.preview_table,[(i,[r['reference'][5:7]+'/'+r['reference'][:4],brl(r['old_cents']) if r['old_cents'] is not None else '-',brl(r['new_cents']) if r['new_cents'] is not None and r['action']!='cancel' else '-',names[r['action']]]) for i,r in enumerate(self.preview_data['rows'])])
            self.preview_label.setText(f"{self.preview_data['changed']} ocorrência(s) prevista(s) afetada(s), {self.preview_data['preserved']} preservada(s).\nPrévia das ocorrências geradas até {self.preview_data['through'][5:7]}/{self.preview_data['through'][:4]}. Realizados, exceções e exclusões individuais não são reescritos. A regra continuará nos meses seguintes conforme a vigência escolhida.")
            self.save_button.setEnabled(True)
            QTimer.singleShot(0,self,self.reveal_preview)
        except (ValueError,sqlite3.Error) as exc:
            self.preview_data=None;self.save_button.setEnabled(False);error_message(self,exc)

    def reveal_preview(self):
        if self.isVisible():self.scroll.ensureWidgetVisible(self.preview_table,0,12)

    def save(self):
        if not self.preview_data:return False
        answer=question(self,'Confirmar alteração da recorrência',f"Aplicar a prévia a partir de {date_text(self.start)[5:7]}/{date_text(self.start)[:4]}?\n\n{self.preview_data['changed']} ocorrência(s) afetada(s); {self.preview_data['preserved']} preservada(s).")
        if answer is not True:return False
        self.service.change_future(self.series_id,month(date_text(self.start)),self.values(),self.request_key,preview_token=self.preview_data['token'],end_month=self.end_month(),stop=self.stop)


class RecurrencesPanel(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window,self.service=window,RecurrenceService(window.service.db)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,14,0,0)
        bar=QHBoxLayout()
        bar.addWidget(button('+ Conta / receita mensal',lambda:window.new_entry(recurring=True),True))
        bar.addWidget(button('Alterar próximas',self.edit))
        bar.addWidget(button('Encerrar futuras',lambda:self.edit(stop=True)))
        bar.addStretch();layout.addLayout(bar)
        hint=label('Crie uma recorrência para o recebimento do dia 15 e outra para o dia 30. As ocorrências futuras nascem pendentes. Editar ou excluir uma linha em Contas e recebimentos afeta somente aquela ocorrência.','hint')
        hint.setWordWrap(True);layout.addWidget(hint)
        self.table=table(['DESCRIÇÃO','TIPO','REPETIÇÃO','VALOR BASE','VENCIMENTO','ÚLTIMA VIGÊNCIA','SITUAÇÃO'])
        self.table.setMinimumHeight(300);layout.addWidget(self.table)
        self.note=label('','subtitle');self.note.setWordWrap(True);layout.addWidget(self.note)

    def refresh(self):
        self.rows=self.service.all()
        fill_table(self.table,[(r['id'],[r['description'],'Receita' if r['kind']=='income' else 'Despesa',f"{r['installment_count']} parcelas" if r['mode']=='installments' else 'Fixa mensal',brl(r['value']),'Último dia' if r['day']==0 else f"Dia {r['day']}",r['start'][5:7]+'/'+r['start'][:4]+' até '+(r['end'][5:7]+'/'+r['end'][:4] if r['end'] else 'sem mês final'),'Ativa' if r['active'] else 'Encerrada']) for r in self.rows])
        self.note.setText(f'{len(self.rows)} recorrência(s). A primeira criação prepara até 12 meses à frente; abrir outros períodos e consultar datas futuras gera o necessário, sem duplicar.')

    def edit(self,checked=False,*,stop=False):
        ident=selected_id(self.table)
        if ident is None:
            QMessageBox.information(self,'Selecione uma recorrência','Clique em uma linha para continuar.');return
        if not stop and self.service.get(ident)['mode']=='installments':
            QMessageBox.information(self,'Editar parcelas','Abra a parcela em Pagar e receber para editar. O novo vencimento pode ser aplicado às próximas parcelas; os valores são ajustados individualmente.');return
        if FutureRuleDialog(self.service,ident,self,from_month=self.window.period()[0],stop=stop).exec():self.window.refresh()
