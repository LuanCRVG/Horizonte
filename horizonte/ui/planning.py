"""Painel de planejamento: posição, agenda e duas quinzenas sem duplicar saldos."""
from datetime import date
import sqlite3
from PySide6.QtCore import QDate,Qt
from PySide6.QtWidgets import QGridLayout,QHBoxLayout,QVBoxLayout,QWidget,QFrame,QHeaderView,QLayout,QCheckBox,QProgressBar
from horizonte.ui.privacy import brl,active as private_active
from horizonte.ui.icons import icon
from horizonte.services.planning import PlanningService
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.widgets import Metric,CashDirectionDelegate,button,card,date_edit,date_text,display_date,fill_table,label,table
from horizonte.ui.entry_actions import EntryActions
from horizonte.ui.dialogs import error_message


class PlanningOverview(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window=window
        self.service=PlanningService(window.service)
        saved=window.service.db.get_setting('planning_scope')
        self.scope=saved if saved in ('15','30','total') else ('15' if date.today().day<=15 else '30')
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(14)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        controls_box=QFrame();controls_box.setObjectName('filterBar')
        self.controls=QGridLayout(controls_box);self.controls.setContentsMargins(16,12,16,12)
        self.controls.setHorizontalSpacing(10);self.controls.setVerticalSpacing(10)
        self.account_label=label('Conta','eyebrow')
        self.account=QComboBox();self.account.setMinimumWidth(165)
        self.query_label=label('Planejar até','eyebrow');self.cutoff=date_edit()
        self.query_shortcuts=QFrame();self.query_shortcuts.setObjectName('segmented')
        shortcuts=QHBoxLayout(self.query_shortcuts)
        shortcuts.setContentsMargins(3,3,3,3);shortcuts.setSpacing(3)
        self.shortcuts=[]
        for title,callback in [('Dia 15',lambda:self.select_period('15')),('Dia 30',lambda:self.select_period('30')),('Total',lambda:self.select_period('total')),('Próxima receita',self.select_next_income)]:
            item=button(title,callback);item.setObjectName('periodShortcut');item.setCheckable(True)
            self.shortcuts.append(item)
            if title!='Próxima receita':shortcuts.addWidget(item)
        self.next_income=self.shortcuts[3];self.next_income.setObjectName('quiet')
        self.shortcuts[1].setToolTip('Segunda quinzena: dias 16 ao último dia real do mês, incluindo o dia 31.')
        self.shortcuts[2].setToolTip('Pendências do mês; o resultado completo das duas quinzenas aparece separadamente.')
        self.link=QCheckBox('Vincular 1ª e 2ª quinzenas')
        self.link.setChecked(window.service.db.get_setting('planning_link_fortnights','0')=='1')
        self.link.setToolTip('Reunir as duas quinzenas sem duplicar valores. O destaque usa pendências; o resultado completo inclui recebidos e pagos.')
        self.more_options=button('Ajustes',self.toggle_options);self.more_options.setObjectName('quiet')
        self.more_options.setCheckable(True);self.more_options.setChecked(self.link.isChecked())
        self.more_options.setToolTip('Data personalizada, próxima receita e vínculo entre quinzenas')
        self.cutoff.setMaximumWidth(155)
        self.controls_wide=None;self.arrange_controls(False);layout.addWidget(controls_box)
        self.toggle_options()
        self.metrics_layout=QGridLayout();self.metrics_layout.setSpacing(12)
        self.metrics={}
        for key,title,note,role in [
            ('balance','SALDO REALIZADO','Dinheiro já disponível','metric'),
            ('income','A RECEBER','Recebimentos pendentes','positive'),
            ('expense','A PAGAR','Contas pendentes','negative'),
            ('projected','SOBRA APÓS AS PENDÊNCIAS','A receber − a pagar','metric'),
        ]:
            metric=Metric(title,note,role);self.metrics[key]=metric
            if key=='projected':
                metric.setObjectName('projectionCard');metric.icon_name='spark'
                metric.value.preferred_size=36;metric.value.setMinimumHeight(43);metric.refresh_icon()
        self.metric_columns=0;self.arrange_metrics(2);layout.addLayout(self.metrics_layout)
        status=QHBoxLayout();status.setSpacing(6)
        self.opinion=label('','subtitle');self.opinion.setWordWrap(True);status.addWidget(self.opinion,1)
        self.help_button=button('Como é calculado?',self.toggle_explanation);self.help_button.setObjectName('quiet')
        self.help_button.setCheckable(True);status.addWidget(self.help_button);layout.addLayout(status)
        self.period_result=label('','hint');self.period_result.setWordWrap(True);layout.addWidget(self.period_result)
        self.explanation=label('','hint');self.explanation.setWordWrap(True);self.explanation.hide();layout.addWidget(self.explanation)
        self.middle=QGridLayout();self.middle.setSpacing(14)
        self.agenda,body=card()
        body.setContentsMargins(18,14,18,12);body.setSpacing(10);body.setAlignment(Qt.AlignmentFlag.AlignTop)
        heading=QHBoxLayout();heading.addWidget(label('Agenda financeira','section'));heading.addStretch()
        see_all=button('Ver tudo ›',lambda:window.navigate(2));see_all.setObjectName('quiet');heading.addWidget(see_all)
        body.addLayout(heading)
        self.agenda_note=label('','subtitle');self.agenda_note.setWordWrap(True);body.addWidget(self.agenda_note)
        self.bills=table(['VENCIMENTO','COMPROMISSO','TIPO','VALOR','SITUAÇÃO'])
        self.bills.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.bills.setItemDelegateForColumn(2,CashDirectionDelegate(self.bills))
        self.bills.setObjectName('agenda');self.bills.setFixedHeight(230)
        self.bills.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        self.bills.horizontalHeader().setStretchLastSection(False)
        self.entry_actions=EntryActions(window,self.bills);body.addWidget(self.bills)
        foot=label('Botão direito na linha para marcar como pago ou recebido.','subtitle')
        foot.setWordWrap(True);body.addWidget(foot)
        self.periods,period_body=card('O mês, em perspectiva')
        period_body.setContentsMargins(16,14,16,14);period_body.setSpacing(10);period_body.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.cards=[];self.card_widgets=[];self.period_buttons=[];self.commitment_bars=[];self.commitment_notes=[];self.remaining_titles=[]
        for index in range(2):
            panel=QFrame();panel.setObjectName('periodBlock')
            panel.setMinimumHeight(130)
            grid=QGridLayout(panel);grid.setContentsMargins(12,10,12,10);grid.setHorizontalSpacing(12);grid.setVerticalSpacing(4)
            badge=button('1ª quinzena' if index==0 else '2ª quinzena',lambda checked=False,i=index:self.select_period('15' if i==0 else '30'))
            badge.setObjectName('periodSelect');badge.setToolTip('Selecionar esta quinzena');self.period_buttons.append(badge)
            grid.addWidget(badge,0,0)
            fields={'range':label('','subtitle')};fields['range'].setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(fields['range'],0,1)
            for row,(key,title) in enumerate((('income','Receitas do período'),('expense','Despesas do período'),('remaining','Resultado sem vínculo')),1):
                title_label=label(title,'subtitle');grid.addWidget(title_label,row,0)
                if key=='remaining':self.remaining_titles.append(title_label)
                fields[key]=label('','eyebrow');fields[key].setAlignment(Qt.AlignmentFlag.AlignRight)
                fields[key].setMinimumHeight(18)
                grid.addWidget(fields[key],row,1)
            fields['projection']=label('','periodValue');fields['projection'].setWordWrap(True)
            grid.addWidget(fields['projection'],4,0,1,2)
            progress=QProgressBar();progress.setRange(0,10000);progress.setTextVisible(False);progress.setFixedHeight(5)
            grid.addWidget(progress,5,0,1,2);self.commitment_bars.append(progress)
            progress_note=label('','subtitle');grid.addWidget(progress_note,6,0,1,2);self.commitment_notes.append(progress_note)
            self.cards.append(fields);self.card_widgets.append(panel);period_body.addWidget(panel)
        self.period_note=label('','subtitle')
        self.period_note.setWordWrap(True);period_body.addWidget(self.period_note)
        self.middle_wide=None;self.arrange_middle(False);layout.addLayout(self.middle)
        self.account.currentIndexChanged.connect(self.account_changed)
        self.cutoff.dateChanged.connect(self.date_changed)
        self.link.toggled.connect(self.link_changed)
        self.selected_month=None;self.last_cutoff=None

    def arrange_metrics(self,columns):
        if columns==self.metric_columns:return
        for index,key in enumerate(('projected','income','expense','balance')):
            metric=self.metrics[key]
            self.metrics_layout.removeWidget(metric);self.metrics_layout.addWidget(metric,index//columns,index%columns)
        for col in range(4):self.metrics_layout.setColumnStretch(col,(6 if col==0 and columns==4 else 4) if col<columns else 0)
        self.metric_columns=columns

    def arrange_controls(self,wide):
        if wide==self.controls_wide:return
        widgets=(self.account_label,self.account,self.query_label,self.cutoff,self.query_shortcuts,self.link,self.next_income,self.more_options)
        for widget in widgets:self.controls.removeWidget(widget)
        for column in range(7):self.controls.setColumnStretch(column,0)
        if wide:
            self.controls.addWidget(self.query_shortcuts,0,0,1,3)
            self.controls.addWidget(self.account_label,0,3);self.controls.addWidget(self.account,0,4,1,2)
            self.controls.addWidget(self.more_options,0,6)
            self.controls.addWidget(self.link,1,0,1,2);self.controls.addWidget(self.next_income,1,2)
            self.controls.addWidget(self.query_label,1,3);self.controls.addWidget(self.cutoff,1,4,1,2)
            self.controls.setColumnStretch(1,1);self.controls.setColumnStretch(4,1)
        else:
            self.controls.addWidget(self.query_shortcuts,0,0,1,3)
            self.controls.addWidget(self.account,0,3,1,3);self.account_label.hide()
            self.controls.addWidget(self.more_options,0,6)
            self.controls.addWidget(self.link,1,0,1,4)
            self.controls.addWidget(self.next_income,1,4,1,3)
            self.controls.addWidget(self.query_label,2,0);self.controls.addWidget(self.cutoff,2,1,1,2)
            self.controls.setColumnStretch(2,1);self.controls.setColumnStretch(3,1)
        self.account_label.setVisible(wide)
        self.controls_wide=wide

    def arrange_middle(self,wide):
        if wide==self.middle_wide:return
        self.middle.removeWidget(self.agenda);self.middle.removeWidget(self.periods)
        self.middle.addWidget(self.agenda,0,0)
        self.middle.addWidget(self.periods,0 if wide else 1,1 if wide else 0)
        self.middle.setColumnStretch(0,3 if wide else 1);self.middle.setColumnStretch(1,2 if wide else 0)
        self.middle_wide=wide

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.arrange_controls(self.width()>=850)
        self.arrange_metrics(4 if self.width()>=940 else 2)
        self.arrange_middle(self.width()>=960)
        self.adjust_agenda_height()

    def adjust_agenda_height(self):
        maximum=390 if self.width()>=1600 else 230
        needed=self.bills.horizontalHeader().height()+self.bills.rowCount()*self.bills.verticalHeader().defaultSectionSize()+4
        self.bills.setFixedHeight(min(maximum,max(230,needed)))

    def toggle_explanation(self):
        self.explanation.setVisible(self.help_button.isChecked())

    def toggle_options(self):
        expanded=self.more_options.isChecked()
        for widget in (self.link,self.next_income,self.query_label,self.cutoff):widget.setVisible(expanded)
        self.more_options.setText('Fechar ajustes' if expanded else 'Ajustes')

    def refresh(self):
        start,end=self.window.period();year,month=map(int,start[:7].split('-'))
        selected=self.account.currentData()
        if self.account.count()==0:
            saved=self.window.service.db.get_setting('planning_account')
            selected=int(saved) if saved.isdigit() else None
        self.account.blockSignals(True);self.account.clear();self.account.addItem('Todas as contas',None)
        for account in self.window.service.accounts():self.account.addItem(account['name']+(' (arquivada)' if account['archived'] else ''),account['id'])
        self.account.setCurrentIndex(max(0,self.account.findData(selected)));self.account.blockSignals(False)
        if self.selected_month!=start:
            if self.scope=='date':self.scope='15' if self.cutoff.date().day()<=15 else '30'
            day=15 if self.scope=='15' else int(end[-2:])
            self.cutoff.blockSignals(True);self.cutoff.setDate(QDate(year,month,day));self.cutoff.blockSignals(False)
            self.selected_month=start
        self.link.blockSignals(True);self.link.setChecked(self.window.service.db.get_setting('planning_link_fortnights','0')=='1');self.link.blockSignals(False)
        self.update_opinion()

    def update_period_cards(self):
        start,_=self.window.period();year,month=map(int,start[:7].split('-'))
        periods=self.service.fortnights(year,month,account_id=self.account.currentData())
        for index,(fields,data) in enumerate(zip(self.cards,periods)):
            for key in ('income','expense','remaining'):fields[key].setText(brl(data[key]))
            last=int(data['end'][-2:]);fields['range'].setText(('01' if last==15 else '16')+' — '+str(last))
            result=data['remaining']
            if index==1 and self.link.isChecked():
                result+=periods[0]['remaining'];title='Resultado completo vinculado (1ª + 2ª)'
                tooltip='Sobra/falta da primeira quinzena + receitas menos despesas da segunda.'
            else:
                title=f'Resultado completo da {index+1}ª quinzena'
                tooltip='Receitas menos despesas somente desta quinzena, incluindo recebidos e pagos.'
            fields['projection'].setText(title+': '+brl(result))
            fields['projection'].setToolTip(tooltip);self.set_result_role(fields['projection'],result)
            show_separate=index==1 and self.link.isChecked()
            fields['remaining'].setVisible(show_separate);self.remaining_titles[index].setVisible(show_separate)
            selected=self.scope==('15' if index==0 else '30')
            self.card_widgets[index].setProperty('selected',selected)
            self.card_widgets[index].style().unpolish(self.card_widgets[index]);self.card_widgets[index].style().polish(self.card_widgets[index])
            ratio=min(10000,max(0,data['expense']*10000//data['income'])) if data['income']>0 else 0
            self.commitment_bars[index].setValue(0 if private_active() else ratio)
            self.commitment_bars[index].setProperty('overcommitted',data['expense']>data['income'])
            self.commitment_bars[index].style().unpolish(self.commitment_bars[index]);self.commitment_bars[index].style().polish(self.commitment_bars[index])
            text='Valores ocultos' if private_active() else f"{data['expense']*100//data['income']}% das receitas comprometidas" if data['income']>0 else 'Sem receitas cadastradas'
            self.commitment_notes[index].setText(text)
        self.period_note.setText('Resultado completo vinculado: a segunda inclui o resultado da primeira.' if self.link.isChecked() else 'Resultados completos de quinzenas independentes, incluindo recebidos e pagos. Clique em uma para consultar as pendências.')

    @staticmethod
    def set_result_role(widget,value):
        widget.setObjectName('forecastNegative' if value<0 else 'forecast')
        widget.style().unpolish(widget);widget.style().polish(widget)

    def select_day(self,day):
        self.select_period('15' if day==15 else '30')

    def select_period(self,scope):
        try:self.window.service.db.set_setting('planning_scope',scope)
        except sqlite3.Error as exc:error_message(self,exc);return
        self.scope=scope
        start,end=self.window.period()
        self.cutoff.blockSignals(True);self.cutoff.setDate(QDate.fromString(start[:8]+'15' if scope=='15' else end,'yyyy-MM-dd'));self.cutoff.blockSignals(False)
        self.update_opinion()

    def link_changed(self,checked):
        try:self.window.service.db.set_setting('planning_link_fortnights','1' if checked else '0')
        except sqlite3.Error as exc:
            self.link.blockSignals(True);self.link.setChecked(not checked);self.link.blockSignals(False);error_message(self,exc);return
        self.update_opinion()

    def date_changed(self,*_):
        self.scope='date';selected=date_text(self.cutoff)
        if selected[:7]!=self.window.period()[0][:7]:
            self.selected_month=selected[:8]+'01'
            self.window.year.blockSignals(True);self.window.month.blockSignals(True)
            self.window.year.setValue(int(selected[:4]));self.window.month.setCurrentIndex(int(selected[5:7])-1)
            self.window.year.blockSignals(False);self.window.month.blockSignals(False)
            self.window.month_changed()
        else:self.update_opinion()

    def select_next_income(self):
        row=self.window.service.db.conn.execute("""SELECT MIN(due_date) FROM entries
            WHERE status='pending' AND deleted_at IS NULL AND kind='income' AND due_date>=?
            AND (? IS NULL OR account_id=?)""",(date.today().isoformat(),self.account.currentData(),self.account.currentData())).fetchone()
        if row[0]:
            self.cutoff.blockSignals(True);self.cutoff.setDate(QDate.fromString(row[0],'yyyy-MM-dd'));self.cutoff.blockSignals(False);self.date_changed()
        else:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self,'Próximo recebimento','Não há recebimento futuro pendente cadastrado para a conta selecionada.')

    def update_opinion(self,*_):
        try:data=self.service.overview(date_text(self.cutoff),account_id=self.account.currentData(),scope=self.scope,linked=self.link.isChecked())
        except (ValueError,sqlite3.Error) as exc:
            if self.last_cutoff:
                self.cutoff.blockSignals(True);self.cutoff.setDate(QDate.fromString(self.last_cutoff,'yyyy-MM-dd'));self.cutoff.blockSignals(False)
            error_message(self,exc);return
        self.last_cutoff=data['cutoff']
        for key,metric in self.metrics.items():metric.set_value(data[key])
        projected=self.metrics['projected']
        pending=data['pending_result']
        projected.heading.setText('FALTA NAS PENDÊNCIAS' if pending<0 else 'SOBRA APÓS AS PENDÊNCIAS')
        projected.set_value(abs(pending))
        interval=display_date(data['start'])+' a '+display_date(data['cutoff'])
        projected.note.setText('A receber − a pagar · '+interval)
        projected.value.setObjectName('negative' if pending<0 else 'metric')
        projected.value.style().unpolish(projected.value);projected.value.style().polish(projected.value)
        self.metrics['balance'].note.setText('Realizado até '+display_date(data['cutoff']))
        self.metrics['balance'].setToolTip('Saldo bancário realizado, apenas informativo. Não é somado à sobra exclusiva da seleção.')
        self.metrics['income'].note.setText('Pendente nesta seleção');self.metrics['expense'].note.setText('Pendente nesta seleção')
        on_day=brl(data['due_on_day'])
        self.agenda_note.setText(f"{len(data['all_rows'])} título(s) de {interval} · {len(data['rows'])} pendente(s) · {on_day} a pagar no último dia. Role para ver todos.")
        self.agenda_note.setToolTip(self.account.currentText())
        mode='Total das duas quinzenas.' if self.scope=='total' else 'Quinzenas vinculadas: inclui a primeira na segunda.' if data['linked'] else 'Seleção independente, sem saldo de outra quinzena.'
        self.period_result.setText(f"Resultado completo da seleção: {brl(data['projected'])} · Receitas {brl(data['income_total'])} − despesas {brl(data['expense_total'])}. Já recebido: {brl(data['income_paid'])} · Já pago: {brl(data['expense_paid'])}.")
        explanation=mode+f" Destaque: ainda a receber {brl(data['income'])} − ainda a pagar {brl(data['expense'])} = {brl(pending)}. Valores já recebidos ou pagos ficam fora desse cálculo. O resultado completo inclui todos os lançamentos da seleção, uma única vez. O saldo bancário é informativo. Pendências vencidas nesta seleção: {brl(data['overdue'])}."
        self.explanation.setText(explanation)
        self.opinion.setText(('Atenção: '+brl(data['overdue'])+' em contas vencidas nesta seleção.' if data['overdue'] else 'Os pagamentos pendentes superam os recebimentos pendentes.' if pending<0 else mode+' O destaque considera apenas valores ainda pendentes.'))
        self.opinion.setToolTip(explanation)
        self.opinion.setObjectName('warning' if data['overdue'] or pending<0 else 'subtitle')
        self.opinion.style().unpolish(self.opinion);self.opinion.style().polish(self.opinion)
        self.metrics['projected'].setToolTip('Somente a receber menos a pagar; não inclui saldo bancário nem valores já realizados. O resultado completo aparece abaixo. Vincular reúne as duas quinzenas; Total soma o mês sem duplicar.')
        for i,item in enumerate(self.shortcuts):item.setChecked(i<3 and self.scope==('15','30','total')[i])
        fill_table(self.bills,[(r['id'],[display_date(r['due_date']),r['description'],'Despesa' if r['kind']=='expense' else 'Receita',brl(r['amount_cents']),'Pendente' if r['status']=='pending' else 'Pago' if r['kind']=='expense' else 'Recebido']) for r in data['all_rows']])
        self.adjust_agenda_height()
        if not data['all_rows']:self.agenda_note.setText('Nenhum título de '+interval)
        self.update_period_cards()

    def account_changed(self):
        self.window.service.db.set_setting('planning_account',self.account.currentData() or '')
        self.refresh()
