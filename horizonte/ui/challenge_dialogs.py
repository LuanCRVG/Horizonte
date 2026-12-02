from datetime import date, datetime
import sqlite3
import uuid
from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QApplication,QCheckBox,QComboBox,QDialog,QDialogButtonBox,QFormLayout,
    QHBoxLayout,QLineEdit,QMessageBox,QPlainTextEdit,QScrollArea,QSpinBox,QVBoxLayout,QWidget,
)
from horizonte.challenge_rules import Plan,month_add
from horizonte.money import cents,number
from horizonte.ui.privacy import brl
from horizonte.ui.dialogs import FormDialog,error_message
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.widgets import button,date_edit,date_text,display_date,fill_table,label,selected_id,table,MoneyEdit
from horizonte.ui.confirmations import question

MONTHS = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro']


def confirm(parent,title,text):
    return question(parent,title,text) is True


class PlanEditor(QDialog):
    def __init__(self,service,parent=None,*,challenge_id=None):
        super().__init__(parent)
        self.service,self.challenge_id,self.request_key = service,challenge_id,uuid.uuid4().hex
        self.row = service.get(challenge_id) if challenge_id else None
        self.expected_revision = self.row['revision'] if self.row else None
        self.preview_data = None
        self.setWindowTitle('Editar cronograma futuro' if self.row else 'Novo desafio financeiro')
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1060,available.width()-60),min(660,available.height()-70))
        self.setMinimumSize(820,420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18)
        split = QHBoxLayout()
        form_widget = QWidget()
        self.form = QFormLayout(form_widget)
        self.form.setSpacing(12)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.title = QLineEdit(self.row['name'] if self.row else '')
        self.title.setMaxLength(80)
        self.description = QPlainTextEdit(self.row['description'] if self.row else '')
        self.description.setMaximumHeight(65)
        self.mode = QComboBox()
        for title,value in [('Fixo','fixed'),('Progressivo','progressive'),('Por meta','target')]:
            self.mode.addItem(title,value)
        self.mode.setCurrentIndex(self.mode.findData(self.row['mode'] if self.row else 'progressive'))
        start = month_add(date.today().replace(day=1).isoformat(),1) if self.row else date.today().replace(day=1).isoformat()
        self.month,self.year = QComboBox(),QSpinBox()
        self.month.addItems(MONTHS)
        self.month.setCurrentIndex(int(start[5:7])-1)
        self.year.setRange(1900,9999)
        self.year.setValue(int(start[:4]))
        start_box = QWidget()
        start_layout = QHBoxLayout(start_box)
        start_layout.setContentsMargins(0,0,0,0)
        start_layout.addWidget(self.month)
        start_layout.addWidget(self.year)
        self.duration = QSpinBox()
        self.duration.setRange(1,600)
        self.duration.setSuffix(' meses')
        future = [r for r in service.schedule(challenge_id) if r['reference_month']>=start] if self.row else []
        self.duration.setValue(max(1,len(future)) if self.row else 12)
        self.first = MoneyEdit(number(future[0]['planned_cents']) if future else '50,00')
        self.increment = MoneyEdit(number(self.row['increment_cents']) if self.row else '50,00')
        self.target = MoneyEdit(number(sum(r['planned_cents'] for r in future)) if future else '1.200,00')
        self.due = QComboBox()
        self.due.addItem('Último dia do mês',0)
        for day in range(1,32):
            self.due.addItem(f'Dia {day}',day)
        if self.row:
            self.due.setCurrentIndex(self.due.findData(self.row['due_day']))
        for text,w in [('Nome',self.title),('Descrição',self.description),('Modalidade',self.mode),('A partir de',start_box),('Duração',self.duration),('Primeiro depósito (R$)',self.first),('Incremento (R$)',self.increment),('Meta total (R$)',self.target),('Vencimento',self.due)]:
            self.form.addRow(text,w)
        hint = label('Um dia inexistente usa o último dia do mês. Na edição, parcelas anteriores ao início, vencidas ou com qualquer depósito ficam preservadas. A prévia mostra o total completo, incluindo essas parcelas.','hint')
        hint.setWordWrap(True)
        self.form.addRow(hint)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(form_widget)
        scroll.setMinimumWidth(350)
        split.addWidget(scroll,2)
        preview_layout = QVBoxLayout()
        preview_layout.addWidget(label('Prévia completa do cronograma','section'))
        self.preview_table = table(['MÊS','VENCIMENTO','PREVISTO','ACUMULADO','TRATAMENTO'])
        preview_layout.addWidget(self.preview_table,1)
        self.preview_total = label('Preencha os valores e gere a prévia antes de salvar.','hint')
        self.preview_total.setWordWrap(True)
        preview_layout.addWidget(self.preview_total)
        preview_layout.addWidget(button('Atualizar prévia',self.preview,True))
        split.addLayout(preview_layout,3)
        layout.addLayout(split,1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText('Confirmar cronograma' if self.row else 'Criar desafio')
        self.save_button.setObjectName('primary')
        self.save_button.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Cancelar')
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        for widget in (self.title,self.first,self.increment,self.target):
            widget.textChanged.connect(self.invalidate)
        self.description.textChanged.connect(self.invalidate)
        for widget in (self.month,self.mode,self.due):
            widget.currentIndexChanged.connect(self.invalidate)
        for widget in (self.year,self.duration):
            widget.valueChanged.connect(self.invalidate)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.mode_changed()

    def mode_changed(self):
        mode = self.mode.currentData()
        for widget,visible in ((self.first,mode!='target'),(self.increment,mode=='progressive'),(self.target,mode=='target')):
            widget.setVisible(visible)
            self.form.labelForField(widget).setVisible(visible)

    def invalidate(self,*_):
        self.preview_data = None
        self.save_button.setEnabled(False)
        self.preview_total.setText('Os dados mudaram. Atualize a prévia para confirmar os novos valores.')

    def plan(self):
        mode = self.mode.currentData()
        return Plan(start=f'{self.year.value():04d}-{self.month.currentIndex()+1:02d}-01',months=self.duration.value(),mode=mode,
            first=cents(self.first.text()) if mode!='target' else 0,
            increment=cents(self.increment.text()) if mode=='progressive' else 0,
            target=cents(self.target.text()) if mode=='target' else 0,due_day=self.due.currentData())

    def preview(self):
        try:
            self.preview_data = self.service.preview(self.plan(),self.challenge_id)
            fill_table(self.preview_table,[(index,[r['reference'][5:7]+'/'+r['reference'][:4],display_date(r['due']),brl(r['planned']),brl(r['accumulated']),'Preservada' if r['preserved'] else 'Novo cronograma']) for index,r in enumerate(self.preview_data['rows'])])
            self.preview_total.setText(f"Total completo: {brl(self.preview_data['total'])}\n{len(self.preview_data['rows'])} parcelas · {self.preview_data['preserved']} preservadas sem alteração.")
            self.save_button.setEnabled(True)
        except (ValueError,sqlite3.Error) as exc:
            self.preview_data = None
            self.save_button.setEnabled(False)
            error_message(self,exc)

    def submit(self):
        if not self.preview_data:
            return
        if self.row and not confirm(self,'Confirmar alteração futura',f"Total anterior: {brl(self.preview_data['old_total'])}\nNovo total completo: {brl(self.preview_data['total'])}\nParcelas preservadas: {self.preview_data['preserved']}.\n\nDepósitos realizados permanecerão intactos. Aplicar o cronograma mostrado na prévia?"):
            return
        self.save_button.setEnabled(False)
        try:
            self.service.save(self.title.text(),self.description.toPlainText(),self.plan(),self.request_key,challenge_id=self.challenge_id,expected_revision=self.expected_revision,preview_token=self.preview_data['token'])
            self.accept()
        except (ValueError,sqlite3.Error,OSError) as exc:
            error_message(self,exc)
            self.save_button.setEnabled(True)


class DepositDialog(FormDialog):
    def __init__(self,service,parcel,parent=None,*,row=None):
        super().__init__('Corrigir depósito' if row else 'Confirmar depósito realizado',parent)
        self.service,self.parcel,self.row,self.request_key = service,parcel,row,uuid.uuid4().hex
        self.setMinimumWidth(550)
        self.value = MoneyEdit(number(row['amount_cents'] if row else parcel['remaining'] or parcel['planned_cents']))
        self.when = date_edit(row['actual_date'] if row else None)
        self.mode,self.source,self.target,self.existing = QComboBox(),QComboBox(),QComboBox(),QComboBox()
        for text,value in [('Somente progresso do desafio','progress'),('Criar transferência entre minhas contas','new_transfer'),('Vincular uma transferência existente','existing_transfer')]:
            self.mode.addItem(text,value)
        for account in service.finance.accounts(False):
            for combo in (self.source,self.target):
                combo.addItem(account['name'],account['id'])
        if self.target.count()>1:
            self.target.setCurrentIndex(1)
        self.available = service.available_transfers()
        for t in self.available:
            self.existing.addItem(f"{display_date(t['date'])} · {brl(t['amount_cents'])} · {t['source_name']} → {t['target_name']}",t['id'])
        self.notes = QPlainTextEdit(row['notes'] if row else '')
        self.notes.setMaximumHeight(60)
        self.reason = QLineEdit()
        self.info = label('','hint')
        self.info.setWordWrap(True)
        self.excess = label('','warning')
        self.excess.setWordWrap(True)
        self.form.addRow(label('Parcela '+parcel['reference_month'][5:7]+'/'+parcel['reference_month'][:4]+' · previsto '+brl(parcel['planned_cents']),'section'))
        for text,w in [('Valor realizado (R$)',self.value),('Data real',self.when),('Como registrar',self.mode),('Origem',self.source),('Conta de reserva',self.target),('Transferência',self.existing),('Observações',self.notes)]:
            self.form.addRow(text,w)
        if row:
            self.form.addRow('Motivo da correção',self.reason)
        self.form.addRow(self.info)
        self.form.addRow(self.excess)
        self.save_button.setText('Confirmar correção' if row else 'Confirmar depósito')
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.existing.currentIndexChanged.connect(self.fill_existing)
        self.value.textChanged.connect(self.show_excess)
        self.mode_changed()

    def mode_changed(self):
        mode = self.mode.currentData()
        for w,visible in ((self.mode,not self.row),(self.source,not self.row and mode=='new_transfer'),(self.target,not self.row and mode=='new_transfer'),(self.existing,not self.row and mode=='existing_transfer')):
            w.setVisible(visible)
            self.form.labelForField(w).setVisible(visible)
        self.value.setEnabled(bool(self.row) or mode!='existing_transfer')
        self.when.setEnabled(bool(self.row) or mode!='existing_transfer')
        if self.row:
            self.info.setText('Este depósito está vinculado a uma transferência. Corrigir valor/data atualizará também os saldos das duas contas e manterá o histórico.' if self.row['transfer_id'] else 'Esta correção altera apenas o progresso do desafio. O valor anterior ficará no histórico.')
        elif mode=='progress':
            self.info.setText('Somente acompanhamento: registra dinheiro que você confirma ter guardado. Não movimenta nem altera o saldo de nenhuma conta.')
        elif mode=='new_transfer':
            self.info.setText('Cria o depósito e a transferência juntos. O dinheiro sai da origem e entra na reserva; guardar em conta própria não é despesa.')
        else:
            self.info.setText('Usa o valor integral e a data da transferência já registrada, sem movimentar as contas novamente. Cada transferência só pode estar em um depósito ativo.')
            self.fill_existing()
        self.show_excess()
        if self.isVisible():
            self.fit_form()

    def fill_existing(self):
        if self.row or self.mode.currentData()!='existing_transfer':
            return
        item = next((r for r in self.available if r['id']==self.existing.currentData()),None)
        if item:
            self.value.setText(number(item['amount_cents']))
            self.when.setDate(QDate.fromString(item['date'],'yyyy-MM-dd'))

    def show_excess(self,*_):
        try:
            value = cents(self.value.text())
        except ValueError:
            self.excess.hide()
            return
        after = self.parcel['actual_cents'] - (self.row['amount_cents'] if self.row else 0) + value
        extra = max(0,after-self.parcel['planned_cents'])
        self.excess.setVisible(extra>0)
        self.excess.setText(f'Excedente nesta parcela: {brl(extra)}. Todo o valor ficará nesta parcela; nada será descartado ou distribuído para outras parcelas.')

    def save(self):
        value,when = cents(self.value.text()),date_text(self.when)
        if self.row:
            if not self.reason.text().strip():
                raise ValueError('Informe o motivo para preservar um histórico compreensível.')
            if not confirm(self,'Confirmar correção','O valor e a data anteriores ficarão no histórico.'+(' A transferência vinculada e os saldos das contas também serão corrigidos.' if self.row['transfer_id'] else '')+'\n\nAplicar a correção?'):
                return False
            self.service.correct_deposit(self.row['id'],value,when,self.reason.text(),expected_revision=self.row['revision'],notes=self.notes.toPlainText())
        else:
            self.service.add_deposit(self.parcel['id'],value,when,self.request_key,mode=self.mode.currentData(),source=self.source.currentData(),target=self.target.currentData(),transfer_id=self.existing.currentData(),notes=self.notes.toPlainText())


class VoidDepositDialog(FormDialog):
    def __init__(self,service,row,parent=None):
        super().__init__('Confirmar estorno de depósito',parent)
        self.service,self.row = service,row
        self.reason = QLineEdit()
        self.linked = QCheckBox('Estornar também a transferência entre as contas')
        self.linked.setChecked(True)
        self.linked.setVisible(bool(row['transfer_id']))
        self.form.addRow(label('Valor que sairá do progresso: '+brl(row['amount_cents']),'section'))
        self.form.addRow('Motivo',self.reason)
        self.form.addRow(self.linked)
        info = label('O depósito permanecerá no histórico como estornado. Com a opção marcada, a origem receberá o valor de volta e a reserva perderá esse valor. Desmarcada, apenas o progresso será removido; as contas manterão a transferência.','warning')
        info.setWordWrap(True)
        self.form.addRow(info)
        self.save_button.setText('Confirmar estorno')

    def save(self):
        self.service.void_deposit(self.row['id'],self.reason.text(),expected_revision=self.row['revision'],void_transfer=self.linked.isChecked() and bool(self.row['transfer_id']))


class DepositHistory(QDialog):
    def __init__(self,service,parcel,parent=None):
        super().__init__(parent)
        self.service,self.parcel = service,parcel
        self.setWindowTitle('Depósitos e histórico de alterações')
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(900,available.width()-60),min(570,available.height()-60))
        layout = QVBoxLayout(self)
        layout.addWidget(label('Parcela '+parcel['reference_month'][5:7]+'/'+parcel['reference_month'][:4],'section'))
        self.records = table(['DATA REAL','VALOR','REGISTRO','SITUAÇÃO'])
        self.records.itemSelectionChanged.connect(self.load_events)
        layout.addWidget(self.records)
        actions = QHBoxLayout()
        actions.addWidget(button('Corrigir selecionado',self.edit))
        actions.addWidget(button('Estornar selecionado',self.void))
        actions.addStretch()
        layout.addLayout(actions)
        layout.addWidget(label('Histórico preservado','section'))
        self.events = table(['REGISTRO (UTC)','AÇÃO','VALOR ANTERIOR','NOVO VALOR','DATA ANTERIOR','NOVA DATA','MOTIVO'])
        layout.addWidget(self.events)
        layout.addWidget(button('Fechar',self.accept))
        self.refresh()

    def refresh(self):
        self.rows = self.service.deposits(self.parcel['id'])
        fill_table(self.records,[(r['id'],[display_date(r['actual_date']),brl(r['amount_cents']),(r['source_name']+' → '+r['target_name']) if r['transfer_id'] else 'Somente progresso','Estornado' if r['voided_at'] else 'Confirmado']) for r in self.rows])
        self.events.setRowCount(0)

    def current(self):
        ident = selected_id(self.records)
        return next((r for r in self.rows if r['id']==ident),None)

    def load_events(self):
        row = self.current() if hasattr(self,'rows') else None
        if not row:
            return
        actions = {'created':'Criado','corrected':'Corrigido','voided':'Estornado'}
        fill_table(self.events,[(r['id'],[datetime.fromisoformat(r['at'].replace('Z','+00:00')).strftime('%d/%m/%Y %H:%M:%S'),actions.get(r['action'],r['action']),brl(r['old_cents']) if r['old_cents'] is not None else '—',brl(r['new_cents']) if r['new_cents'] is not None else '—',display_date(r['old_date']),display_date(r['new_date']),r['reason']]) for r in self.service.history(row['id'])])

    def edit(self):
        row = self.current()
        if not row or row['voided_at']:
            QMessageBox.information(self,'Selecione um depósito ativo','Selecione um depósito confirmado para corrigir.')
            return
        parcel = next(r for r in self.service.schedule(self.parcel['challenge_id']) if r['id']==self.parcel['id'])
        if DepositDialog(self.service,parcel,self,row=row).exec():
            self.refresh()

    def void(self):
        row = self.current()
        if not row or row['voided_at']:
            QMessageBox.information(self,'Selecione um depósito ativo','Selecione um depósito confirmado para estornar.')
            return
        if VoidDepositDialog(self.service,row,self).exec():
            self.refresh()
