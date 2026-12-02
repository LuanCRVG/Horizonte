import sqlite3
from PySide6.QtWidgets import QComboBox,QGridLayout,QHBoxLayout,QMessageBox,QProgressBar,QVBoxLayout,QWidget
from horizonte.ui.privacy import brl
from horizonte.services.challenges import ChallengeService
from horizonte.ui.challenge_dialogs import PlanEditor,DepositDialog,DepositHistory,confirm
from horizonte.ui.dialogs import error_message
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.widgets import Metric,button,display_date,fill_table,label,selected_id,table
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QStyle,QStyleOptionViewItem,QStyledItemDelegate
from horizonte.ui.theme import colors

CHALLENGE_STATE_ROLE=int(Qt.ItemDataRole.UserRole)+24


class ChallengeScheduleDelegate(QStyledItemDelegate):
    def paint(self,painter,option,index):
        if index.data(CHALLENGE_STATE_ROLE)!='Concluído':
            super().paint(painter,option,index);return
        c=colors();styled=QStyleOptionViewItem(option);self.initStyleOption(styled,index)
        selected=bool(styled.state & QStyle.StateFlag.State_Selected)
        if index.column()==7:styled.font.setBold(True)
        # A folha global da tabela substitui a paleta do delegate. Desenhar
        # explicitamente mantém o verde também na seleção e na troca de tema.
        painter.save();painter.fillRect(styled.rect,QColor(c['success_selected' if selected else 'success_bg']))
        painter.setPen(QColor(c['success_text']));painter.setFont(styled.font)
        rect=styled.rect.adjusted(8,0,-2,0)
        from PySide6.QtGui import QFontMetrics
        text=QFontMetrics(styled.font).elidedText(styled.text,styled.textElideMode,rect.width())
        painter.drawText(rect,int(styled.displayAlignment|Qt.AlignmentFlag.AlignVCenter),text)
        painter.restore()


class ChallengesPage(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window,self.service = window,ChallengeService(window.service.db)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0,0,0,0)
        self.layout.setSpacing(16)
        bar = QHBoxLayout()
        self.choose = QComboBox()
        self.choose.setMinimumWidth(200)
        self.choose.currentIndexChanged.connect(self.load)
        bar.addWidget(self.choose,1)
        bar.addWidget(button('+ Novo desafio',self.create,True))
        self.edit_button = button('Editar futuro',self.edit)
        self.archive_button = button('Arquivar',self.archive)
        bar.addWidget(self.edit_button)
        bar.addWidget(self.archive_button)
        self.layout.addLayout(bar)
        self.description = label('','subtitle')
        self.description.setWordWrap(True)
        self.layout.addWidget(self.description)
        self.metric_layout = QGridLayout()
        self.metric_layout.setSpacing(12)
        self.metrics = [Metric('META DO CRONOGRAMA','Total planejado',icon_name='Desafios'),Metric('✓ DEPOSITADO','Somente depósitos confirmados','positive'),Metric('FALTA GUARDAR','Restante para a meta',icon_name='Orçamentos'),Metric('PARCELAS CONCLUÍDAS','Situação calculada pelos depósitos',icon_name='calendar')]
        self.columns = 0
        self.arrange(4)
        self.layout.addLayout(self.metric_layout)
        self.progress = QProgressBar()
        self.progress.setRange(0,10000)
        self.progress.setTextVisible(False)
        self.layout.addWidget(self.progress)
        self.status = label('','hint')
        self.status.setWordWrap(True)
        self.layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.deposit_button = button('✓ Concluir / registrar depósito',self.deposit,True)
        actions.addWidget(self.deposit_button)
        actions.addWidget(button('Ver depósitos / corrigir / estornar',self.history))
        actions.addStretch()
        self.layout.addLayout(actions)
        self.table = table(['REGISTRAR','MÊS','VENCIMENTO','PREVISTO','ACUM. PREVISTO','REALIZADO','ACUM. REALIZADO','SITUAÇÃO'])
        self.table.setItemDelegate(ChallengeScheduleDelegate(self.table))
        self.table.setMinimumHeight(280)
        self.table.cellDoubleClicked.connect(lambda row,column:self.deposit(ident=self.rows[row]['id']) if row<len(self.rows) else None)
        self.layout.addWidget(self.table)
        policy = label('Excedentes ficam integralmente na parcela escolhida, sem redistribuição automática. O cronograma e os totais abrangem todo o desafio; o mês do cabeçalho não filtra os depósitos. Clique em □ para confirmar o valor e a data reais.','subtitle')
        policy.setWordWrap(True)
        self.layout.addWidget(policy)
        self.rows = []

    def arrange(self,columns):
        if columns==self.columns:
            return
        for index,metric in enumerate(self.metrics):
            self.metric_layout.removeWidget(metric)
            self.metric_layout.addWidget(metric,index//columns,index%columns)
        for column in range(4):
            self.metric_layout.setColumnStretch(column,1 if column<columns else 0)
        self.columns = columns

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.arrange(2 if self.width()<960 else 4)

    def refresh(self):
        selected = self.choose.currentData()
        self.choose.blockSignals(True)
        self.choose.clear()
        for row in self.service.all():
            self.choose.addItem(row['name']+(' (arquivado)' if row['archived'] else ''),row['id'])
        self.choose.setCurrentIndex(max(0,self.choose.findData(selected)))
        self.choose.blockSignals(False)
        self.load()

    def load(self,*_):
        ident = self.choose.currentData()
        self.edit_button.setEnabled(ident is not None)
        self.archive_button.setEnabled(ident is not None)
        self.deposit_button.setEnabled(ident is not None)
        if ident is None:
            self.rows = []
            self.table.setRowCount(0)
            self.description.setText('Crie seu primeiro desafio e veja a prévia antes de salvar.')
            self.status.setText('Valores apenas planejados não contam como dinheiro guardado.')
            for metric in self.metrics:
                metric.set_value(0)
            self.metrics[3].value.setText('0 de 0')
            self.progress.setValue(0)
            self.completed_appearance(False)
            return
        challenge = self.service.get(ident)
        self.archive_button.setText('Reativar' if challenge['archived'] else 'Arquivar')
        self.deposit_button.setEnabled(not challenge['archived'])
        self.edit_button.setEnabled(not challenge['archived'])
        self.description.setText(challenge['description'] or 'Planeje sua reserva e confirme apenas o que foi efetivamente depositado.')
        totals = self.service.totals(ident)
        for metric,key in zip(self.metrics,('planned','actual','remaining')):
            metric.set_value(totals[key])
        self.metrics[3].value.setText(f"{totals['completed']} de {totals['count']}")
        self.progress.setValue(min(10000,totals['percent']))
        self.completed_appearance(totals['count']>0 and totals['completed']==totals['count'])
        self.status.setText(f"Progresso: {totals['percent']//100},{totals['percent']%100:02d}%  ·  Vencido ainda não depositado: {brl(totals['overdue'])}  ·  Excesso sobre a meta: {brl(totals['excess'])}")
        self.rows = self.service.schedule(ident)
        fill_table(self.table,[(r['id'],['',r['reference_month'][5:7]+'/'+r['reference_month'][:4],display_date(r['due_date']),brl(r['planned_cents']),brl(r['accumulated_planned']),brl(r['actual_cents']),brl(r['accumulated_actual']),('✓ ' if r['state']=='Concluído' else '◐ ' if r['state']=='Parcial' else '◷ ')+r['state']+(' · em atraso' if r['overdue'] else '')+((' · excedente '+brl(r['excess'])) if r['excess'] else '')]) for r in self.rows])
        for index,row in enumerate(self.rows):
            for column in range(self.table.columnCount()):self.table.item(index,column).setData(CHALLENGE_STATE_ROLE,row['state'])
            mark = button('✓' if row['state']=='Concluído' else '◐' if row['state']=='Parcial' else '□',lambda checked=False,pid=row['id']:self.deposit(ident=pid))
            if row['state']=='Concluído':mark.setObjectName('challengeDone')
            mark.setAccessibleName(('Etapa concluída' if row['state']=='Concluído' else 'Etapa parcial' if row['state']=='Parcial' else 'Etapa pendente')+' — registrar depósito')
            mark.setToolTip('Confirmar um depósito realizado para esta parcela')
            mark.setEnabled(not challenge['archived'])
            self.table.setCellWidget(index,0,mark)

    def completed_appearance(self,completed):
        self.progress.setProperty('completed',completed)
        self.progress.style().unpolish(self.progress);self.progress.style().polish(self.progress)
        self.status.setObjectName('success' if completed else 'hint')
        self.status.style().unpolish(self.status);self.status.style().polish(self.status)

    def create(self):
        editor = PlanEditor(self.service,self)
        if editor.exec():
            self.window.refresh()
            self.choose.setCurrentIndex(self.choose.findData(self.service.db.conn.execute('SELECT id FROM challenges WHERE request_key=?',(editor.request_key,)).fetchone()[0]))

    def edit(self):
        if self.choose.currentData() is not None and PlanEditor(self.service,self,challenge_id=self.choose.currentData()).exec():
            self.window.refresh()

    def current_parcel(self,ident=None):
        ident = ident if ident is not None else selected_id(self.table)
        row = next((r for r in self.rows if r['id']==ident),None)
        if not row:
            QMessageBox.information(self,'Selecione uma parcela','Clique em uma parcela do cronograma para continuar.')
        return row

    def deposit(self,checked=False,*,ident=None):
        row = self.current_parcel(ident)
        if row and DepositDialog(self.service,row,self).exec():
            self.window.refresh()

    def history(self):
        row = self.current_parcel()
        if row:
            DepositHistory(self.service,row,self).exec()
            self.window.refresh()

    def archive(self):
        ident = self.choose.currentData()
        if ident is None:
            return
        archived = not self.service.get(ident)['archived']
        if confirm(self,'Arquivar desafio' if archived else 'Reativar desafio','Os depósitos e o cronograma serão preservados. Deseja continuar?'):
            try:
                self.service.archive(ident,archived)
                self.window.refresh()
            except (ValueError,sqlite3.Error) as exc:
                error_message(self,exc)
