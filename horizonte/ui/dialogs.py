import sqlite3
import uuid
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QVBoxLayout,QScrollArea,QWidget,QApplication,QCheckBox,QSpinBox,
)
from horizonte.money import cents,number
from horizonte.ui.privacy import brl
from horizonte.ui.widgets import date_edit, date_text, label, MoneyEdit, display_date
from horizonte.ui.confirmations import question
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.category_appearance import CategoryAppearance, add_category_item


def error_message(parent, exc):
    if isinstance(exc, ValueError):
        message = str(exc)
    elif isinstance(exc, sqlite3.IntegrityError):
        message = 'Já existe um cadastro com esse nome ou a operação viola uma regra do histórico. Confira os dados.'
    elif isinstance(exc, sqlite3.Error):
        message = 'Não foi possível acessar o banco. Verifique se outra instância está aberta e tente novamente. Seus dados não foram descartados.'
    else:
        message = 'Não foi possível concluir. Verifique espaço em disco, permissão de acesso e disponibilidade da pasta escolhida.'
    QMessageBox.warning(parent, 'Confira a operação', message)


class FormDialog(QDialog):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(470)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(24, 20, 24, 20)
        self.layout.setSpacing(16)
        self.form_widget = QWidget()
        self.form = QFormLayout(self.form_widget)
        self.form.setContentsMargins(0,0,0,0)
        self.form.setSpacing(12)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.form_widget)
        self.layout.addWidget(self.scroll,1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText('Salvar')
        self.save_button.setObjectName('primary')
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Cancelar')
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        self.layout.addWidget(self.buttons)
        self._sized = False

    def fit_form(self):
        available = self.screen().availableGeometry() if self.screen() else QApplication.primaryScreen().availableGeometry()
        wanted_width = max(self.minimumWidth(),self.form.sizeHint().width()+48)
        wanted_height = self.form.sizeHint().height()+self.buttons.sizeHint().height()+64
        self.resize(min(wanted_width,self.maximumWidth(),available.width()-50),min(wanted_height,710,available.height()-60))

    def showEvent(self,event):
        super().showEvent(event)
        if not self._sized:
            self.fit_form()
            self._sized = True

    def submit(self):
        self.save_button.setEnabled(False)
        try:
            result = self.save()
            if result is False:
                self.save_button.setEnabled(True)
                return
        except (ValueError, sqlite3.Error, OSError) as exc:
            error_message(self, exc)
            self.save_button.setEnabled(True)
        else:
            self.accept()


class AccountDialog(FormDialog):
    def __init__(self, service, row=None, parent=None):
        super().__init__('Editar conta' if row else 'Nova conta', parent)
        self.service, self.row = service, row
        self.name = QLineEdit(row['name'] if row else '')
        self.name.setMaxLength(80)
        self.kind = QComboBox()
        self.kind.addItems(['Corrente', 'Dinheiro', 'Poupança', 'Outra'])
        self.opening = MoneyEdit(number(row['opening_cents']) if row else '0,00', signed=True)
        self.reference = date_edit(row['reference_date'] if row else None)
        if row:
            self.kind.setCurrentText(row['kind'])
        self.form.addRow('Nome', self.name)
        self.form.addRow('Tipo', self.kind)
        self.form.addRow('Saldo inicial (R$)', self.opening)
        self.form.addRow('Data de referência', self.reference)
        note = label('O saldo inicial representa o saldo antes das movimentações da data de referência.\nContas com histórico têm saldo inicial e data protegidos.', 'hint')
        note.setWordWrap(True)
        self.form.addRow(note)
        if row and service._used(service.db.conn, 'accounts', row['id']):
            self.opening.setEnabled(False)
            self.reference.setEnabled(False)

    def save(self):
        self.service.save_account(self.name.text(), self.kind.currentText(), cents(self.opening.text(), signed=True), date_text(self.reference), self.row['id'] if self.row else None)


class CategoryDialog(FormDialog):
    def __init__(self, service, row=None, parent=None):
        super().__init__('Editar categoria' if row else 'Nova categoria', parent)
        self.service, self.row = service, row
        self.name = QLineEdit(row['name'] if row else '')
        self.name.setMaxLength(80)
        self.kind = QComboBox()
        self.kind.addItem('↓ Despesa', 'expense')
        self.kind.addItem('↑ Receita', 'income')
        if row:
            self.kind.setCurrentIndex(self.kind.findData(row['kind']))
            self.kind.setEnabled(not service._used(service.db.conn, 'categories', row['id']))
        self.form.addRow('Nome', self.name)
        self.form.addRow('Tipo', self.kind)

        self.setMinimumWidth(630);self.setMaximumWidth(700)
        self.appearance=CategoryAppearance(row,self)
        self.name.textChanged.connect(self.appearance.set_name)
        self.form.addRow(self.appearance)

    def save(self):
        icon_key,color=self.appearance.value()
        self.service.save_category(self.name.text(), self.kind.currentData(), self.row['id'] if self.row else None,icon_key=icon_key,color=color)


class EntryDialog(FormDialog):
    def __init__(self, service, row=None, parent=None, *, initial_kind=None):
        super().__init__(('Editar conta a receber' if row['kind']=='income' else 'Editar conta a pagar') if row else ('Nova conta a receber' if initial_kind=='income' else 'Nova conta a pagar'), parent)
        self.service, self.row = service, row
        self.request_key = uuid.uuid4().hex
        self.description = QLineEdit(row['description'] if row else '')
        self.description.setMaxLength(160)
        self.value = MoneyEdit(number(row['amount_cents']) if row else '')
        self.value.setPlaceholderText('0,00')
        self.kind = QComboBox()
        self.kind.addItem('↓ Despesa', 'expense')
        self.kind.addItem('↑ Receita', 'income')
        if not row and initial_kind in ('income','expense'):
            self.kind.setCurrentIndex(self.kind.findData(initial_kind))
        self.account, self.category, self.status = QComboBox(), QComboBox(), QComboBox()
        for account in service.accounts():
            if not account['archived'] or (row and account['id'] == row['account_id']):
                self.account.addItem(account['name'] + (' (arquivada)' if account['archived'] else ''), account['id'])
        self.status.addItem('◷ Pendente — fora do saldo realizado', 'pending')
        self.status.addItem('✓ Realizado — altera o saldo da conta', 'paid')
        self.due = date_edit(row['due_date'] if row else None)
        self.paid = date_edit(row['paid_date'] if row else None)
        self.notes = QPlainTextEdit(row['notes'] if row else '')
        self.notes.setMaximumHeight(65)
        self.notes.setPlaceholderText('Opcional')
        self.kind.currentIndexChanged.connect(self.fill_categories)
        self.status.currentIndexChanged.connect(lambda: self.paid.setEnabled(self.status.currentData() == 'paid'))
        if row:
            self.kind.setCurrentIndex(self.kind.findData(row['kind']))
            self.account.setCurrentIndex(self.account.findData(row['account_id']))
            self.status.setCurrentIndex(self.status.findData(row['status']))
        self.fill_categories()
        if row:
            self.category.setCurrentIndex(self.category.findData(row['category_id']))
        self.paid.setEnabled(self.status.currentData() == 'paid')
        for title, widget in [('Descrição', self.description), ('Tipo', self.kind), ('Valor (R$)', self.value), ('Conta', self.account), ('Categoria', self.category), ('Vencimento', self.due), ('Situação', self.status), ('Pagamento / recebimento', self.paid), ('Observações', self.notes)]:
            self.form.addRow(title, widget)
        self.repetition=QComboBox()
        for title, mode in [('Não recorrente','none'),('Parcelar','installments'),('Fixa mensal','monthly')]:
            self.repetition.addItem(title,mode)
        self.repeat_day=QComboBox()
        for day in range(1,32):
            self.repeat_day.addItem(f'Dia {day}',day)
        self.repeat_day.addItem('Último dia do mês',0)
        self.repeat_day.setCurrentIndex(self.repeat_day.findData(self.due.date().day()))
        self.forever=QCheckBox('Sem mês final')
        self.forever.setChecked(True)
        self.repeat_months=QSpinBox()
        self.repeat_months.setRange(1,600)
        self.repeat_months.setValue(12)
        self.repeat_months.setSuffix(' meses')
        self.installment_basis=QComboBox()
        self.installment_basis.addItem('Valor total a dividir','total')
        self.installment_basis.addItem('Valor de cada parcela','each')
        self.installment_count=QSpinBox()
        self.installment_count.setRange(2,600)
        self.installment_count.setValue(2)
        self.installment_count.setSuffix(' vezes')
        self.installment_note=label('','hint')
        self.installment_note.setWordWrap(True)
        self._changing_day=False
        repetition_position=self.form.getWidgetPosition(self.due)[0]+1
        if not row or not row['series_id']:
            self.form.insertRow(repetition_position,'Repetição',self.repetition)
            repetition_position+=1
            from datetime import date
            historical=bool(row) and row['due_date'][:7]<date.today().isoformat()[:7]
            self.repeat_note=label('O registro antigo será preservado; as repetições começarão no próximo mês. Lançamentos avulsos de outros meses não são vinculados automaticamente.' if historical else 'A repetição começa no mês do vencimento. Cada mês gera uma ocorrência pendente; os recebimentos dos dias 15 e 30 devem ter recorrências separadas.','hint')
            self.repeat_note.setWordWrap(True)
            for fields in [(self.repeat_note,),('Vencimento mensal',self.repeat_day),(self.forever,),
                           ('Quantidade de meses',self.repeat_months),('Valor informado',self.installment_basis),
                           ('Parcelar em',self.installment_count),(self.installment_note,)]:
                self.form.insertRow(repetition_position,*fields);repetition_position+=1
            self.repetition.currentIndexChanged.connect(self.repeat_changed)
            self.forever.toggled.connect(self.repeat_changed)
            self.installment_basis.currentIndexChanged.connect(self.update_installment_preview)
            self.installment_count.valueChanged.connect(self.update_installment_preview)
            self.value.textChanged.connect(self.update_installment_preview)
            self.repeat_day.currentIndexChanged.connect(self.repeat_day_changed)
            self.due.dateChanged.connect(self.due_changed)
            self.repeat_changed()
        else:
            series=self.service.db.conn.execute('SELECT * FROM recurring_series WHERE id=?',(row['series_id'],)).fetchone()
            self.form.insertRow(repetition_position,'Repetição',label(f"Parcelado · {row['installment_number']}/{series['installment_count']}" if series['mode']=='installments' else 'Fixa mensal'))
            repetition_position+=1
            self.propagate_due = QCheckBox('Aplicar o novo vencimento às próximas ocorrências')
            self.propagate_due.setEnabled(False)
            self.form.insertRow(repetition_position,self.propagate_due)
            repetition_position+=1
            note=label('Por padrão, altera somente este lançamento. A opção acima aplica o dia do novo vencimento às próximas pendências, mantendo o mês de cada ocorrência. Meses curtos usam o último dia disponível. Pagos, recebidos, vencidos e ajustes individuais são preservados. Os outros campos alteram somente este lançamento.','hint')
            note.setWordWrap(True)
            self.form.insertRow(repetition_position,note)
            self.due.dateChanged.connect(self.update_due_scope)
        order=[self.description,self.kind,self.value,self.account,self.category,self.due]
        order+=([self.repetition,self.repeat_day,self.forever,self.repeat_months,self.installment_basis,self.installment_count]
                if not row or not row['series_id'] else [self.propagate_due])
        order+=[self.status,self.paid,self.notes]
        for first,second in zip(order,order[1:]):QWidget.setTabOrder(first,second)
        self.setMinimumWidth(600)
        self.setMaximumWidth(640)

    def update_due_scope(self, *_):
        changed = date_text(self.due) != self.row['due_date']
        self.propagate_due.setEnabled(changed)
        if not changed:
            self.propagate_due.setChecked(False)

    def repeat_changed(self,*_):
        enabled=self.repetition.currentData()=='monthly'
        if hasattr(self,'repeat_note'):self.repeat_note.setVisible(enabled)
        for widget,visible in ((self.repeat_day,enabled),(self.forever,enabled),(self.repeat_months,enabled and not self.forever.isChecked())):
            widget.setVisible(visible)
            field_label=self.form.labelForField(widget)
            if field_label:
                field_label.setVisible(visible)
        installments=self.repetition.currentData()=='installments'
        for widget in (self.installment_basis,self.installment_count,self.installment_note):
            widget.setVisible(installments)
            field_label=self.form.labelForField(widget)
            if field_label:field_label.setVisible(installments)
        self.update_installment_preview()
        if self.isVisible():
            self.fit_form()

    def repeat_day_changed(self,*_):
        if self.repetition.currentData()!='monthly':
            return
        from horizonte.services.recurrences import due_date
        self._changing_day=True
        self.due.setDate(self.due.date().fromString(due_date(date_text(self.due),self.repeat_day.currentData()),'yyyy-MM-dd'))
        self._changing_day=False

    def due_changed(self,*_):
        if not self._changing_day:
            self.repeat_day.blockSignals(True)
            self.repeat_day.setCurrentIndex(self.repeat_day.findData(self.due.date().day()))
            self.repeat_day.blockSignals(False)
        self.update_installment_preview()

    def update_installment_preview(self,*_):
        if self.repetition.currentData()!='installments':return
        from horizonte.services.recurrences import installment_values,month,month_add,due_date
        try:
            count=self.installment_count.value()
            total,base,last=installment_values(cents(self.value.text()),count,self.installment_basis.currentData())
            first=date_text(self.due)
            end=due_date(month_add(month(first),count-1),int(first[-2:]))
            self.installment_note.setText(f"Total: {brl(total)}. {count-1} parcela(s) de {brl(base)} e a última de {brl(last)}.\nPrimeira: {display_date(first)} · Última: {display_date(end)}. A diferença de centavos fica na última parcela. Cada mês terá seu próprio lançamento, identificado como 1/{count}, 2/{count}…")
        except ValueError:
            self.installment_note.setText('Informe o valor, a quantidade e o primeiro vencimento para conferir as parcelas antes de salvar.')

    def fill_categories(self):
        self.category.clear()
        for cat in self.service.categories(kind=self.kind.currentData()):
            if not cat['archived'] or (self.row and cat['id'] == self.row['category_id']):
                add_category_item(self.category,cat,cat['name'] + (' (arquivada)' if cat['archived'] else ''))

    def save(self):
        if self.account.currentData() is None or self.category.currentData() is None:
            raise ValueError('Cadastre uma conta e uma categoria ativa para o tipo selecionado.')
        values=dict(description=self.description.text(), kind=self.kind.currentData(),
            value=cents(self.value.text()), account_id=self.account.currentData(), category_id=self.category.currentData(),
            due=date_text(self.due), status=self.status.currentData(), paid=date_text(self.paid),
            notes=self.notes.toPlainText(), request_key=self.request_key, entry_id=self.row['id'] if self.row else None,expected_revision=self.row['revision'] if self.row else None)
        if self.row and self.row['series_id'] and self.propagate_due.isChecked():
            from horizonte.services.entry_recurrences import EntryRecurrenceService
            service = EntryRecurrenceService(self.service.db)
            preview = service.preview_due(self.row['id'], values['due'], expected_revision=self.row['revision'])
            message = (f"Este lançamento vencerá em {display_date(values['due'])}.\n\n"
                f"Aplicar o dia {preview['day']} às próximas ocorrências? "
                f"{preview['changed']} vencimento(s) já gerado(s) serão alterados e "
                f"{preview['preserved']} ocorrência(s) protegida(s) serão mantidas.\n\n"
                'Os próximos meses manterão seus valores, descrições, contas e categorias. '
                'O prazo final da recorrência será mantido. Meses ainda não gerados também usarão esse dia.')
            if question(self, 'Alterar próximos vencimentos', message) is not True:
                return False
            service.save_due(values, preview_token=preview['token'])
        elif self.repetition.currentData()=='installments' and (not self.row or not self.row['series_id']):
            from horizonte.services.recurrences import RecurrenceService
            RecurrenceService(self.service.db).create_installments(values,self.installment_count.value(),self.installment_basis.currentData(),self.request_key)
        elif self.repetition.currentData()=='monthly' and (not self.row or not self.row['series_id']):
            from horizonte.services.recurrences import RecurrenceService,month,month_add
            end=None if self.forever.isChecked() else month_add(month(values['due']),self.repeat_months.value()-1)
            RecurrenceService(self.service.db).create(values,self.repeat_day.currentData(),self.request_key,end_month=end)
        else:
            self.service.save_entry(**values)


class SettlementDialog(FormDialog):
    def __init__(self,service,row,parent=None):
        income = row['kind']=='income'
        super().__init__('Marcar como recebido' if income else 'Marcar como pago',parent)
        self.service,self.row = service,dict(row)
        self.setMaximumWidth(580)
        description=label(row['description'],'section');description.setWordWrap(True)
        self.form.addRow(description)
        account=label(row['account_name']);account.setWordWrap(True)
        self.form.addRow('Conta',account)
        from horizonte.ui.widgets import display_date
        self.form.addRow('Vencimento',label(display_date(row['due_date'])))
        self.value=MoneyEdit(number(row['amount_cents']))
        self.when=date_edit()
        from PySide6.QtCore import QDate
        self.when.setMaximumDate(QDate.currentDate())
        self.form.addRow('Valor recebido (R$)' if income else 'Valor pago (R$)',self.value)
        self.form.addRow('Data do recebimento' if income else 'Data do pagamento',self.when)
        note=label('A baixa quita esta ocorrência pelo valor informado. Se o valor variar, somente esta ocorrência será ajustada. As próximas repetições mantêm seus valores.','hint')
        note.setWordWrap(True);self.form.addRow(note)
        self.save_button.setText('Confirmar recebimento' if income else 'Confirmar pagamento')
        self.receipts=None
        if not income:
            from horizonte.ui.receipts import ReceiptPicker
            self.receipts=ReceiptPicker(self);self.form.addRow(self.receipts)

    def save(self):
        from horizonte.services.receipts import ReceiptService
        with self.service.db.transaction():
            self.service.settle_entry(self.row['id'],cents(self.value.text()),date_text(self.when),expected_revision=self.row['revision'])
            if self.receipts and self.receipts.images:ReceiptService(self.service.db).add(self.row['id'],self.receipts.images)


class TransferDialog(FormDialog):
    def __init__(self, service, parent=None, *, row=None):
        super().__init__('Corrigir transferência' if row else 'Transferir entre minhas contas', parent)
        self.row = row
        self.service, self.request_key = service, uuid.uuid4().hex
        self.source, self.target = QComboBox(), QComboBox()
        for account in service.accounts():
            if account['archived'] and (not row or account['id'] not in (row['source_id'],row['target_id'])):
                continue
            for combo in (self.source, self.target):
                combo.addItem(account['name'], account['id'])
        if self.target.count() > 1:
            self.target.setCurrentIndex(1)
        self.value, self.description, self.when = MoneyEdit(), QLineEdit(), date_edit()
        self.description.setMaxLength(160)
        self.value.setPlaceholderText('0,00')
        for title, widget in [('Conta de origem', self.source), ('Conta de destino', self.target), ('Valor (R$)', self.value), ('Data realizada', self.when), ('Descrição (opcional)', self.description)]:
            self.form.addRow(title, widget)
        note = label('Uma transferência movimenta suas duas contas na mesma operação. Não é receita nem despesa. O saldo da origem pode ficar negativo.', 'hint')
        note.setWordWrap(True)
        self.form.addRow(note)
        self.reason = QLineEdit()
        if row:
            self.source.setCurrentIndex(self.source.findData(row['source_id']))
            self.target.setCurrentIndex(self.target.findData(row['target_id']))
            self.value.setText(number(row['amount_cents']))
            self.when.setDate(self.when.date().fromString(row['date'],'yyyy-MM-dd'))
            self.description.setText(row['description'])
            self.form.addRow('Motivo da correção',self.reason)

    def save(self):
        if self.source.count() < 2:
            raise ValueError('Cadastre pelo menos duas contas ativas para transferir.')
        if self.row:
            impact = self.service.transfer_impact(self.row['id'])
            if impact:
                answer = question(self,'Atualizar desafio vinculado',f"O depósito do desafio «{impact['challenge_name']}» será corrigido junto com a transferência. O progresso e os saldos das contas serão atualizados na mesma operação.\n\nConfirma a correção?")
                if answer is not True:
                    return False
            self.service.correct_transfer(self.row['id'],self.source.currentData(),self.target.currentData(),cents(self.value.text()),date_text(self.when),self.description.text(),self.reason.text(),expected_revision=self.row['revision'])
        else:
            self.service.transfer(self.source.currentData(), self.target.currentData(), cents(self.value.text()), date_text(self.when), self.description.text(), self.request_key)
