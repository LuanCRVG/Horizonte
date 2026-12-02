from collections import defaultdict
from datetime import date
import sqlite3
import uuid
from pathlib import Path
from PySide6.QtCore import QUrl,Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)
from horizonte.ui.privacy import brl
from horizonte.services.backup import validate_backup
from horizonte.services.reset import ResetService
from horizonte.services.entry_recurrences import EntryRecurrenceService
from horizonte.ui.confirmations import question
from horizonte.category_styles import ICON_LABELS
from horizonte.ui.category_appearance import add_category_item, decorate_categories
from horizonte.services.challenges import ChallengeService
from horizonte.ui.planning import PlanningOverview
from horizonte.ui.recurrences import RecurrencesPanel
from horizonte.ui.entry_actions import EntryActions
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.dialogs import AccountDialog, CategoryDialog, EntryDialog, TransferDialog, error_message
from horizonte.ui.widgets import (
    ExpenseBars, Metric, button, card, date_edit, date_text, display_date,
    fill_table, label, selected_id, table,
)


def ask(parent, title, text):
    return question(parent, title, text) is True


class Page(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.service = window.service
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(18)

    def act(self, fn):
        try:
            result = fn()
            self.window.refresh()
            return result
        except (ValueError, sqlite3.Error, OSError) as exc:
            error_message(self, exc)

    def need_selection(self, widget):
        ident = selected_id(widget)
        if ident is None:
            QMessageBox.information(self, 'Selecione um registro', 'Clique em uma linha da tabela para continuar.')
        return ident


class SummaryPage(Page):
    def __init__(self,window):
        super().__init__(window)
        self.planning=PlanningOverview(window)
        self.sections=QGridLayout();self.sections.setContentsMargins(0,0,0,0);self.sections.setSpacing(20)
        self.layout.addLayout(self.sections)
        self.analysis_column=QWidget();analysis_layout=QVBoxLayout(self.analysis_column)
        analysis_layout.setContentsMargins(0,0,0,0);analysis_layout.setSpacing(14)
        self.details_toggle=button('Análises do mês  ›',self.toggle_details)
        self.details_toggle.setCheckable(True)
        analysis_layout.addWidget(self.details_toggle)
        self.details=QWidget();detail=QVBoxLayout(self.details);self.details_layout=detail
        detail.setContentsMargins(0,0,0,0);detail.setSpacing(14)
        note=label('Realizado no mês · todas as contas. Estes valores são diferentes da previsão da conta selecionada acima.','subtitle')
        note.setWordWrap(True);detail.addWidget(note)
        self.metrics_layout=QGridLayout();self.metrics_layout.setSpacing(12);self.metrics={}
        for key,title,note,role in [
            ('income','RECEITAS REALIZADAS','Recebidas no mês','positive'),
            ('expense','DESPESAS REALIZADAS','Pagas no mês','negative'),
            ('result','RESULTADO DO MÊS','Receitas menos despesas','metric'),
            ('balance','SALDO DAS CONTAS','Posição no fim do mês','metric'),
        ]:self.metrics[key]=Metric(title,note,role)
        self.metrics_columns=0;self.arrange_metrics(4);detail.addLayout(self.metrics_layout)
        self.insights=QGridLayout();self.insights.setSpacing(14)
        self.reserves,reserve_body=card('Suas reservas')
        from PySide6.QtWidgets import QProgressBar
        self.challenge_widgets=[]
        for i in range(3):
            name=label('','section');amount=label('','subtitle');progress=QProgressBar()
            progress.setRange(0,10000);progress.setTextVisible(False);progress.setFixedHeight(10)
            reserve_body.addWidget(name);reserve_body.addWidget(amount);reserve_body.addWidget(progress)
            self.challenge_widgets.append((name,amount,progress))
        self.challenge_empty=label('Crie um desafio e acompanhe aqui o que já guardou.','subtitle')
        self.challenge_empty.setWordWrap(True);reserve_body.addWidget(self.challenge_empty)
        reserve_body.addWidget(button('Abrir desafios ›',lambda:window.navigate(5)))
        self.expenses,expense_body=card('Despesas realizadas por categoria')
        self.chart=ExpenseBars();expense_body.addWidget(self.chart)
        self.insights_wide=None;self.arrange_insights(False);detail.addLayout(self.insights)
        accounts,accounts_body=card('Saldos das contas')
        accounts_body.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.accounts_text=label('');self.accounts_text.setWordWrap(True);accounts_body.addWidget(self.accounts_text)
        recent,recent_body=card('Últimos lançamentos do mês')
        recent_body.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.recent=table(['DESCRIÇÃO','CATEGORIA','DATA¹','SITUAÇÃO','VALOR'])
        self.recent_actions=EntryActions(window,self.recent);self.recent.setFixedHeight(165);recent_body.addWidget(self.recent)
        self.history=QWidget();self.history_layout=QGridLayout(self.history)
        self.history_layout.setContentsMargins(0,0,0,0);self.history_layout.setSpacing(14)
        self.account_card,self.recent_card=accounts,recent
        detail.addWidget(self.history);analysis_layout.addWidget(self.details);self.details.hide()
        self.side_analysis=None;self.arrange_sections();self.layout.addStretch()

    def toggle_details(self):
        visible=self.details_toggle.isChecked();self.details.setVisible(visible)
        self.details_toggle.setText('Análises do mês  ⌄' if visible else 'Análises do mês  ›')
        self.arrange_sections()

    def arrange_sections(self):
        side=self.width()>=2200 and self.details_toggle.isChecked()
        if side!=self.side_analysis:
            self.sections.removeWidget(self.planning);self.sections.removeWidget(self.analysis_column)
            self.sections.addWidget(self.planning,0,0,alignment=Qt.AlignmentFlag.AlignTop)
            self.sections.addWidget(self.analysis_column,0 if side else 1,1 if side else 0,2 if side else 1,1,alignment=Qt.AlignmentFlag.AlignTop)
            if side:
                self.details_layout.removeWidget(self.history)
                self.sections.addWidget(self.history,1,0,alignment=Qt.AlignmentFlag.AlignTop)
            else:
                self.sections.removeWidget(self.history);self.details_layout.addWidget(self.history)
            self.history_layout.removeWidget(self.account_card);self.history_layout.removeWidget(self.recent_card)
            self.history_layout.addWidget(self.account_card,0,0)
            self.history_layout.addWidget(self.recent_card,0 if side else 1,1 if side else 0)
            self.history_layout.setColumnStretch(0,1);self.history_layout.setColumnStretch(1,2 if side else 0)
            self.sections.setColumnStretch(0,2 if side else 1);self.sections.setColumnStretch(1,1 if side else 0)
            self.side_analysis=side
        self.history.setVisible(self.details_toggle.isChecked())
        self.arrange_metrics(2 if side or self.width()<940 else 4)
        self.arrange_insights(not side and self.width()>=900)

    def arrange_metrics(self,columns):
        if self.metrics_columns==columns:return
        for index,metric in enumerate(self.metrics.values()):
            self.metrics_layout.removeWidget(metric);self.metrics_layout.addWidget(metric,index//columns,index%columns)
        for col in range(4):self.metrics_layout.setColumnStretch(col,1 if col<columns else 0)
        self.metrics_columns=columns

    def arrange_insights(self,wide):
        if self.insights_wide==wide:return
        self.insights.removeWidget(self.reserves);self.insights.removeWidget(self.expenses)
        self.insights.addWidget(self.reserves,0,0);self.insights.addWidget(self.expenses,0 if wide else 1,1 if wide else 0)
        self.insights.setColumnStretch(0,1);self.insights.setColumnStretch(1,1 if wide else 0);self.insights_wide=wide

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'side_analysis'):self.arrange_sections()

    def refresh(self):
        start,end=self.window.period();self.planning.refresh()
        challenges=ChallengeService(self.service.db);active=[r for r in challenges.all() if not r['archived']][:3]
        for index,widgets in enumerate(self.challenge_widgets):
            for widget in widgets:widget.setVisible(index<len(active))
            if index<len(active):
                row=active[index];totals=challenges.totals(row['id']);name,amount,progress=widgets
                name.setText(row['name']);name.setWordWrap(True)
                amount.setText(brl(totals['actual'])+' de '+brl(totals['planned'])+' · '+f"{totals['percent']//100},{totals['percent']%100:02d}%")
                amount.setWordWrap(True);progress.setValue(min(10000,totals['percent']))
        self.challenge_empty.setVisible(not active)
        data=self.service.summary(start,end)
        for key,metric in self.metrics.items():metric.set_value(data[key])
        balances=self.service.balances(end)
        self.accounts_text.setText('\n\n'.join(f"{r['name']}{' · arquivada' if r['archived'] else ''}    {brl(r['balance'])}" for r in balances) or 'Cadastre sua primeira conta em Minhas contas.')
        entries=self.service.entries(start,end);expenses=defaultdict(int)
        for r in entries:
            if r['status']=='paid' and r['kind']=='expense':expenses[r['category_name']]+=r['amount_cents']
        categories=self.service.categories()
        self.chart.set_values(sorted(expenses.items(),key=lambda pair:pair[1],reverse=True), {c['name']:c['color'] for c in categories if c['kind']=='expense'})
        fill_table(self.recent,[(r['id'],[r['description'],r['category_name'],display_date(r['paid_date'] or r['due_date']),'Realizado' if r['status']=='paid' else 'Pendente',('+' if r['kind']=='income' else '−')+' '+brl(r['amount_cents'])]) for r in entries[:3]])
        decorate_categories(self.recent,entries[:3],categories,1)


class RegistryPage(Page):
    def __init__(self, window, entity):
        super().__init__(window)
        self.entity = entity
        self.rows = []
        bar = QHBoxLayout()
        bar.addWidget(button('+ Nova conta' if entity == 'accounts' else '+ Nova categoria', self.add, True))
        bar.addWidget(button('Editar', self.edit))
        bar.addWidget(button('Excluir / arquivar', self.remove))
        bar.addWidget(button('Reativar', self.reactivate))
        bar.addStretch()
        self.layout.addLayout(bar)
        note = label('Cadastros utilizados são arquivados: continuam no histórico e nos saldos. Você pode reativá-los quando precisar.', 'hint')
        note.setWordWrap(True)
        self.layout.addWidget(note)
        self.table = table(['NOME', 'TIPO', 'SALDO INICIAL', 'REFERÊNCIA', 'SALDO HOJE', 'SITUAÇÃO'] if entity == 'accounts' else ['NOME', 'TIPO', 'ÍCONE', 'COR', 'SITUAÇÃO'])
        self.table.setMinimumHeight(350)
        self.table.cellDoubleClicked.connect(lambda *_: self.edit())
        self.layout.addWidget(self.table)
        self.empty = label('', 'subtitle')
        self.layout.addWidget(self.empty)

    def refresh(self):
        self.rows = self.service.accounts() if self.entity == 'accounts' else self.service.categories()
        balances = {r['id']: r['balance'] for r in self.service.balances()}
        data = []
        for r in self.rows:
            values = [r['name'], r['kind'], brl(r['opening_cents']), display_date(r['reference_date']), brl(balances[r['id']]) if r['id'] in balances else 'Referência futura'] if self.entity == 'accounts' else [r['name'], '↑ Receita' if r['kind'] == 'income' else '↓ Despesa', ICON_LABELS[r['icon_key']], r['color']]
            data.append((r['id'], values + ['Arquivada' if r['archived'] else 'Ativa']))
        fill_table(self.table, data)
        if self.entity == 'categories':
            decorate_categories(self.table,self.rows,self.rows,0,id_field='id')
        self.empty.setText('Nenhum cadastro. Use o botão acima para começar.' if not data else f'{len(data)} cadastro(s) • inclua apenas os saldos que deseja acompanhar')

    def dialog(self, row=None):
        cls = AccountDialog if self.entity == 'accounts' else CategoryDialog
        if cls(self.service, row, self).exec():
            self.window.refresh()

    def add(self):
        self.dialog()

    def edit(self):
        ident = self.need_selection(self.table)
        if ident is not None:
            self.dialog(next(r for r in self.rows if r['id'] == ident))

    def remove(self):
        ident = self.need_selection(self.table)
        if ident is None:
            return
        used = self.service._used(self.service.db.conn, self.entity, ident)
        text = 'Este cadastro possui histórico e será arquivado. Seus lançamentos e saldos serão preservados.' if used else 'Este cadastro ainda não foi utilizado e será excluído.'
        if ask(self, 'Arquivar cadastro' if used else 'Excluir cadastro', text + '\n\nDeseja continuar?'):
            self.act(lambda: self.service.remove_or_archive(self.entity, ident))

    def reactivate(self):
        ident = self.need_selection(self.table)
        if ident is not None:
            self.act(lambda: self.service.reactivate(self.entity, ident))


class TransactionsPage(Page):
    def __init__(self, window):
        super().__init__(window)
        self.tabs = QTabWidget()
        entries_widget = QWidget()
        entries_layout = QVBoxLayout(entries_widget)
        entries_layout.setContentsMargins(0, 14, 0, 0)
        entries_layout.setSpacing(12)
        shortcuts=QHBoxLayout()
        shortcuts.addWidget(button('+ Conta a pagar',lambda:window.new_entry(initial_kind='expense'),True))
        shortcuts.addWidget(button('+ Recebimento',lambda:window.new_entry(initial_kind='income')))
        self.kind=QComboBox()
        self.kind.addItem('Contas e recebimentos',None)
        self.kind.addItem('Só contas a pagar','expense')
        self.kind.addItem('Só recebimentos','income')
        shortcuts.addWidget(self.kind)
        shortcuts.addStretch()
        entries_layout.addLayout(shortcuts)
        self.filter_layout = QGridLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Buscar descrição ou observação…')
        self.search.setMinimumWidth(190)
        self.account, self.category, self.status, self.basis = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.status.addItem('Todas as situações', None)
        self.status.addItem('◷ Pendente', 'pending')
        self.status.addItem('✓ Realizado', 'paid')
        self.filter_widgets = (self.search,self.account,self.category,self.status)
        self.filter_columns = 0
        self.arrange_filters(2)
        entries_layout.addLayout(self.filter_layout)
        filter2 = QHBoxLayout()
        filter2.setSpacing(4)
        self.start, self.end = date_edit(window.period()[0]), date_edit(window.period()[1])
        self.basis.addItem('Data de movimentação¹', 'movement')
        self.basis.addItem('Data de vencimento', 'due')
        filter2.addWidget(label('De'))
        filter2.addWidget(self.start)
        filter2.addWidget(label('até'))
        filter2.addWidget(self.end)
        filter2.addWidget(self.basis)
        filter2.addWidget(button('Aplicar filtros', self.apply_filters, True))
        filter2.addStretch()
        entries_layout.addLayout(filter2)
        bar = QHBoxLayout()
        self.settle_button=button('Dar baixa',self.settle_current,True)
        self.settle_button.setEnabled(False)
        bar.addWidget(self.settle_button)
        bar.addWidget(button('Editar selecionado', self.edit))
        bar.addWidget(button('Excluir lançamento', self.remove))
        self.receipts_button=button('Comprovantes…',lambda:self.entry_actions.receipts_current())
        self.receipts_button.setEnabled(False);bar.addWidget(self.receipts_button)
        bar.addStretch()
        entries_layout.addLayout(bar)
        self.table = table(['DESCRIÇÃO', 'TIPO', 'CATEGORIA', 'CONTA', 'VENCIMENTO', 'PAGAMENTO', 'SITUAÇÃO', 'VALOR'])
        self.table.setMinimumHeight(270)
        self.entry_actions=EntryActions(window,self.table)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self.edit())
        entries_layout.addWidget(self.table)
        self.totals = label('', 'hint')
        self.totals.setWordWrap(True)
        entries_layout.addWidget(self.totals)
        explanation = label('¹ Realizado usa o pagamento/recebimento; pendente usa o vencimento. A busca ignora maiúsculas e acentos.', 'subtitle')
        explanation.setWordWrap(True)
        entries_layout.addWidget(explanation)
        self.tabs.addTab(entries_widget, 'Contas e recebimentos')
        transfers_widget = QWidget()
        transfer_layout = QVBoxLayout(transfers_widget)
        transfer_layout.setContentsMargins(0, 14, 0, 0)
        bar2 = QHBoxLayout()
        bar2.addWidget(button('+ Transferir entre contas', self.new_transfer, True))
        bar2.addWidget(button('Corrigir selecionada', self.edit_transfer))
        bar2.addWidget(button('Estornar selecionada', self.void_transfer))
        bar2.addStretch()
        transfer_layout.addLayout(bar2)
        transfer_note = label('Transferências realizadas no mês do topo. Elas não compõem os totais de receitas e despesas.', 'hint')
        transfer_note.setWordWrap(True)
        transfer_layout.addWidget(transfer_note)
        self.transfer_table = table(['DATA', 'ORIGEM', 'DESTINO', 'DESCRIÇÃO', 'VALOR', 'SITUAÇÃO'])
        self.transfer_table.setMinimumHeight(330)
        transfer_layout.addWidget(self.transfer_table)
        self.tabs.addTab(transfers_widget, 'Transferências')
        self.recurring=RecurrencesPanel(window)
        self.tabs.addTab(self.recurring,'Recorrências')
        self.layout.addWidget(self.tabs)
        self.rows = []
        self.kind.currentIndexChanged.connect(self.apply_filters)
        hint=label('Dê baixa pelo botão direito sobre uma linha ou selecione-a e clique em Dar baixa. Confira o valor e a data antes de confirmar.','subtitle')
        hint.setWordWrap(True);entries_layout.addWidget(hint)

    def arrange_filters(self,columns):
        if columns==self.filter_columns:
            return
        for index,widget in enumerate(self.filter_widgets):
            self.filter_layout.removeWidget(widget)
            self.filter_layout.addWidget(widget,index//columns,index%columns)
        for column in range(4):
            self.filter_layout.setColumnStretch(column,1 if column<columns else 0)
        self.filter_columns = columns

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.arrange_filters(2 if self.width()<900 else 4)

    def month_changed(self):
        start, end = self.window.period()
        self.start.setDate(self.start.date().fromString(start, 'yyyy-MM-dd'))
        self.end.setDate(self.end.date().fromString(end, 'yyyy-MM-dd'))

    def refresh(self):
        for combo, records, title in [(self.account, self.service.accounts(), 'Todas as contas'), (self.category, self.service.categories(), 'Todas as categorias')]:
            value = combo.currentData()
            combo.clear()
            combo.addItem(title, None)
            for row in records:
                suffix = ' (arquivada)' if row['archived'] else ''
                if combo is self.category:
                    suffix += ' · receita' if row['kind'] == 'income' else ' · despesa'
                if combo is self.category:
                    add_category_item(combo,row,row['name']+suffix)
                else:
                    combo.addItem(row['name'] + suffix, row['id'])
            index = combo.findData(value)
            combo.setCurrentIndex(max(0, index))
        if date_text(self.start) <= date_text(self.end):
            self.load_entries()
        start, end = self.window.period()
        fill_table(self.transfer_table, [(r['id'], [display_date(r['date']), r['source_name'], r['target_name'], r['description'], brl(r['amount_cents']), 'Estornada' if r['voided_at'] else '✓ Realizada']) for r in self.service.transfers(start, end)])
        self.recurring.refresh()

    def apply_filters(self):
        try:
            self.load_entries()
        except (ValueError, sqlite3.Error) as exc:
            error_message(self, exc)

    def load_entries(self):
        self.rows = self.service.entries(date_text(self.start), date_text(self.end), query=self.search.text(), account_id=self.account.currentData(), category_id=self.category.currentData(), status=self.status.currentData(), basis=self.basis.currentData(),kind=self.kind.currentData())
        fill_table(self.table, [(r['id'], [r['description'], '↑ Recebimento' if r['kind'] == 'income' else '↓ Conta a pagar', r['category_name'], r['account_name'], display_date(r['due_date']), display_date(r['paid_date']), ('✓ Recebido' if r['kind']=='income' else '✓ Pago') if r['status'] == 'paid' else '◷ Pendente', brl(r['amount_cents'])]) for r in self.rows])
        decorate_categories(self.table,self.rows,self.service.categories(),2)
        self.selection_changed()
        totals = {(kind, state): sum(r['amount_cents'] for r in self.rows if r['kind'] == kind and r['status'] == state) for kind in ('income', 'expense') for state in ('paid', 'pending')}
        self.totals.setText(f"{len(self.rows)} lançamento(s) filtrado(s)\nRealizados: receitas {brl(totals['income','paid'])} · despesas {brl(totals['expense','paid'])}   |   Pendentes: a receber {brl(totals['income','pending'])} · a pagar {brl(totals['expense','pending'])}")

    def selection_changed(self):
        ident=selected_id(self.table)
        row=next((r for r in self.rows if r['id']==ident),None)
        self.settle_button.setEnabled(bool(row and row['status']=='pending'))
        self.settle_button.setText(('Marcar como recebido' if row['kind']=='income' else 'Marcar como pago') if row and row['status']=='pending' else 'Dar baixa')
        count=self.service.db.conn.execute('SELECT count(*) FROM receipts WHERE entry_id=?',(ident,)).fetchone()[0] if row else 0
        self.receipts_button.setEnabled(bool(row and ((row['kind']=='expense' and row['status']=='paid') or count)))
        self.receipts_button.setText(f'Comprovantes ({count})…' if count else 'Comprovantes…')

    def settle_current(self):
        self.entry_actions.settle_current()

    def edit(self):
        ident = self.need_selection(self.table)
        if ident is not None:
            if EntryDialog(self.service, next(r for r in self.rows if r['id'] == ident), self).exec():
                self.window.refresh()

    def remove(self):
        ident = self.need_selection(self.table)
        row=next((r for r in self.rows if r['id']==ident),None)
        if row is None:
            return
        if row['series_id']:
            try:
                service=EntryRecurrenceService(self.service.db)
                preview=service.preview_delete(ident,expected_revision=row['revision'])
                scope='as demais parcelas' if preview['mode']=='installments' else 'a recorrência'
                message=(f"Deseja excluir também {scope} de «{row['description']}»?\n\n"
                    f"Sim: exclui este lançamento e {len(preview['delete_ids'])} próxima(s) pendência(s), "
                    'inclusive ajustes individuais, e encerra as repetições a partir desta ocorrência.\n'
                    'Não: exclui somente este lançamento e mantém a recorrência.\n'
                    'Cancelar: mantém todos os dados.\n\n'
                    'Outros pagamentos/recebimentos realizados e contas vencidas serão preservados. '
                    'O lançamento escolhido sairá dos totais e do saldo, mesmo se já realizado.')
                answer=question(self,'Excluir lançamento e recorrência',message,allow_cancel=True)
                if answer is None:
                    return
                if answer:
                    self.act(lambda:service.delete(ident,expected_revision=row['revision'],request_key=uuid.uuid4().hex,preview_token=preview['token']))
                else:
                    self.act(lambda:self.service.delete_entry(ident,expected_revision=row['revision']))
            except (ValueError,sqlite3.Error) as exc:
                error_message(self,exc)
        elif ask(self, 'Excluir lançamento', 'O lançamento sairá dos totais e do saldo. Um registro interno da exclusão será preservado.\n\nConfirma a exclusão?'):
            self.act(lambda: self.service.delete_entry(ident,expected_revision=row['revision']))

    def new_transfer(self):
        if TransferDialog(self.service, self).exec():
            self.window.refresh()

    def void_transfer(self):
        ident = self.need_selection(self.transfer_table)
        impact = self.service.transfer_impact(ident) if ident is not None else None
        consequence = f"\nO depósito vinculado ao desafio «{impact['challenge_name']}» também será estornado e seu progresso diminuirá." if impact else ''
        if ident is not None and ask(self, 'Estornar transferência', 'A origem receberá de volta o valor e o destino perderá o mesmo valor. Isso é uma correção do registro local, não uma operação bancária.'+consequence+'\n\nConfirma o estorno?'):
            self.act(lambda: self.service.void_transfer(ident))

    def edit_transfer(self):
        ident = self.need_selection(self.transfer_table)
        if ident is not None:
            row = self.service._get(self.service.db.conn,'transfers',ident)
            if row['voided_at']:
                QMessageBox.information(self,'Transferência estornada','Uma transferência estornada é preservada no histórico. Registre uma nova se necessário.')
                return
            if TransferDialog(self.service,self,row=row).exec():
                self.window.refresh()


class SettingsPage(Page):
    def __init__(self, window):
        super().__init__(window)
        appearance,body=card('Aparência')
        row=QHBoxLayout()
        row.addWidget(label('Tema do aplicativo'))
        self.theme=QComboBox()
        self.theme.addItem('Claro','light');self.theme.addItem('Escuro','dark')
        row.addWidget(self.theme);row.addStretch()
        body.addLayout(row)
        note=label('A escolha é salva neste computador e aplicada às telas, formulários, menus e gráficos. Você também pode alternar pelo botão no cabeçalho.','subtitle')
        note.setWordWrap(True);body.addWidget(note)
        self.layout.addWidget(appearance)
        self.sync_theme()
        self.theme.currentIndexChanged.connect(self.theme_changed)
        connection, connection_layout = card('Horizonte no celular')
        text = label('Sincronize manualmente com o Android pela rede de casa. O computador precisa estar ligado e a conexão aberta. Seus dados são enviados diretamente entre os aparelhos.', 'subtitle')
        text.setWordWrap(True)
        connection_layout.addWidget(text)
        connection_layout.addWidget(button('Sincronizar com o celular…', window.open_local_sync, True))
        self.layout.addWidget(connection)
        from horizonte.ui.updates import UpdateSettings
        self.layout.addWidget(UpdateSettings(window))
        box, layout = card('Cópias de segurança')
        text = label('Um backup completo guarda todo o banco. A primeira abertura do dia cria uma cópia consistente automaticamente. Mantenha uma segunda cópia em outro dispositivo.', 'subtitle')
        text.setWordWrap(True)
        layout.addWidget(text)
        self.backup_folder = label('')
        self.backup_folder.setWordWrap(True)
        layout.addWidget(self.backup_folder)
        layout.addWidget(button('Escolher pasta de backup', self.choose_folder),0,Qt.AlignmentFlag.AlignLeft)
        bar = QHBoxLayout()
        bar.addWidget(label('Manter as últimas'))
        self.retention = QSpinBox()
        self.retention.setRange(1, 365)
        self.retention.setSuffix(' cópias')
        bar.addWidget(self.retention)
        bar.addWidget(button('Salvar retenção', self.save_retention))
        bar.addStretch()
        layout.addLayout(bar)
        self.last_backup = label('', 'hint')
        self.last_backup.setWordWrap(True)
        layout.addWidget(self.last_backup)
        actions = QHBoxLayout()
        actions.addWidget(button('Fazer backup agora', self.manual, True))
        actions.addWidget(button('Restaurar backup…', self.restore))
        actions.addStretch()
        layout.addLayout(actions)
        note = label('A retenção se aplica às cópias diárias, manuais e de sincronização em cada pasta. Cópias anteriores a migrações, restaurações e limpeza ficam preservadas na pasta local. Pastas sincronizadas recebem apenas backups concluídos.', 'subtitle')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.layout.addWidget(box)
        storage, storage_layout = card('Armazenamento e privacidade')
        self.storage_label = label('')
        self.storage_label.setWordWrap(True)
        storage_layout.addWidget(self.storage_label)
        warning = label('O banco SQLite e os backups não são criptografados. Quem tiver acesso aos arquivos poderá lê-los. Para proteger o acesso, use sua conta do Windows e a criptografia do dispositivo. Backup protege contra perda de dados; não substitui controle de acesso.', 'warning')
        warning.setWordWrap(True)
        storage_layout.addWidget(warning)
        storage_layout.addWidget(button('Abrir pasta dos dados', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.service.db.path.parent)))))
        self.layout.addWidget(storage)
        reset, reset_layout = card('Começar do zero')
        note = label('Apaga contas, categorias, receitas, despesas, transferências, recorrências, orçamentos, investimentos, desafios, comprovantes e todo o histórico financeiro. O tema e as preferências de backup são mantidos.', 'subtitle')
        note.setWordWrap(True)
        reset_layout.addWidget(note)
        note = label('Você precisará confirmar. Antes de apagar, o aplicativo cria e verifica um backup local completo. Se o backup falhar, a limpeza será cancelada. As cópias de segurança existentes são preservadas.', 'warning')
        note.setWordWrap(True)
        reset_layout.addWidget(note)
        bar = QHBoxLayout()
        self.reset_button = button('Zerar todos os dados…', self.reset_data)
        self.reset_button.setObjectName('danger')
        bar.addWidget(self.reset_button)
        bar.addStretch()
        reset_layout.addLayout(bar)
        self.layout.addWidget(reset)
        from horizonte import __version__
        self.layout.addWidget(label('Horizonte '+__version__+' • Uso local e offline • Sem telemetria ou credenciais bancárias', 'subtitle'))
        self.layout.addStretch()

    def refresh(self):
        self.sync_theme()
        backup = self.window.backup
        self.backup_folder.setText('Destino dos backups: ' + str(backup.folder))
        self.retention.setValue(int(self.service.db.get_setting('backup_retention', '30')))
        last = self.service.db.get_setting('last_backup')
        from datetime import datetime
        last = datetime.fromisoformat(last).strftime('%d/%m/%Y às %H:%M:%S') if last else 'nenhum backup concluído'
        self.last_backup.setText('Último backup bem-sucedido: ' + last + '\n' + self.service.db.get_setting('last_backup_path'))
        self.storage_label.setText('Banco ativo: ' + str(self.service.db.path) + '\nAtualizar ou reinstalar o aplicativo não remove esta pasta. Não mova o banco ativo para uma pasta sincronizada.')

    def sync_theme(self):
        self.theme.blockSignals(True)
        self.theme.setCurrentIndex(self.theme.findData(self.window.theme_mode))
        self.theme.blockSignals(False)

    def theme_changed(self):
        try:self.window.set_theme(self.theme.currentData())
        except (ValueError,sqlite3.Error) as exc:
            self.sync_theme();error_message(self,exc)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Destino dos backups', str(self.window.backup.folder))
        if folder:
            self.act(lambda: self.service.db.set_setting('backup_directory', folder))

    def save_retention(self):
        self.act(lambda: self.service.db.set_setting('backup_retention', self.retention.value()))

    def manual(self):
        target = self.act(lambda: self.window.backup.create())
        if target:
            self.window.notice.hide()
            QMessageBox.information(self, 'Backup concluído', 'Cópia criada e verificada:\n' + str(target))

    def restore(self):
        source, _ = QFileDialog.getOpenFileName(self, 'Selecionar backup', str(self.window.backup.folder), 'Backup Horizonte (*.sqlite3);;Todos os arquivos (*)')
        if not source:
            return
        try:
            details = validate_backup(Path(source))
            if ask(self, 'Restaurar todos os dados', f"Backup compatível: {details['accounts']} conta(s), {details['entries']} lançamento(s).\n\nTodo o estado atual será substituído pelo backup escolhido. Antes, será criada uma cópia de segurança local do estado atual. Se essa cópia falhar, nada será restaurado.\n\nDeseja continuar?"):
                safety = self.window.backup.restore(Path(source))
                self.window.refresh()
                QMessageBox.information(self, 'Restauração concluída', 'Dados restaurados. Cópia do estado anterior:\n' + str(safety))
        except (ValueError, sqlite3.Error, OSError) as exc:
            error_message(self, exc)

    def reset_data(self):
        confirmation = QMessageBox(self)
        confirmation.setWindowTitle('Zerar todos os dados?')
        confirmation.setIcon(QMessageBox.Icon.Warning)
        confirmation.setText('Tem certeza de que deseja zerar todos os dados?')
        confirmation.setInformativeText(
            'Todas as contas, categorias, receitas, despesas, transferências, '
            'recorrências, orçamentos, desafios, comprovantes e históricos serão apagados.\n\n'
            'O tema, as preferências de backup e as cópias existentes serão mantidos. '
            'Antes da limpeza será criado um backup local verificado. '
            'Para recuperar os dados depois, use Restaurar backup.'
        )
        erase = confirmation.addButton('Sim, zerar os dados', QMessageBox.ButtonRole.DestructiveRole)
        erase.setObjectName('danger')
        cancel = confirmation.addButton('Cancelar', QMessageBox.ButtonRole.RejectRole)
        confirmation.setDefaultButton(cancel)
        confirmation.setEscapeButton(cancel)
        confirmation.exec()
        if confirmation.clickedButton() != erase:
            return
        self.reset_button.setEnabled(False)
        try:
            safety = ResetService(self.service.db, self.window.backup).reset()
            # Evita manter tabelas antigas quando havia um intervalo de filtro inválido.
            self.window.pages[2].month_changed()
            self.window.pages[6].month_changed()
            self.window.refresh()
            QMessageBox.information(
                self, 'Dados zerados',
                'O aplicativo está pronto para começar do zero. '
                'Cadastre sua primeira conta e suas categorias.\n\n'
                'Backup do estado anterior (use Restaurar backup para recuperar):\n' + str(safety)
            )
        except (ValueError, sqlite3.Error, OSError) as exc:
            error_message(self, exc)
        finally:
            self.reset_button.setEnabled(True)
