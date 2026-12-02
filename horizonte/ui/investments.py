"""Carteira, preços públicos e simulação local de aportes por metas."""
import csv,json,queue,re,sqlite3,threading
from datetime import date,datetime
from decimal import Decimal
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QUrl,QRectF
from PySide6.QtGui import QColor,QPainter,QDesktopServices
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QTabWidget,QLineEdit,QPlainTextEdit,QCheckBox,QSpinBox,QDoubleSpinBox,QFileDialog,QMessageBox,QDialog,QDialogButtonBox,QHeaderView,QMenu
from horizonte.investments import CLASSES,CLASS_COLORS,SCALE,units,units_number,split_cents
from horizonte.services.investments import InvestmentService,read_import
from horizonte.services.investment_quotes import fetch_quotes
from horizonte.services.planning import PlanningService
from horizonte.money import cents,number
from horizonte.ui.privacy import brl,active
from horizonte.ui.theme import colors
from horizonte.ui.widgets import Metric,MoneyEdit,ReadableComboBox,button,card,label,table,fill_table,selected_id,date_edit,date_text,display_date
from horizonte.ui.dialogs import FormDialog,error_message
from horizonte.ui.confirmations import question
from horizonte.exporting import destination,csv_text


def quantity_text(value):return '••••' if active() else units_number(value)
def price_text(value):return '—' if value is None else ('R$ ••••' if active() else 'R$ '+units_number(value,2))
def percent_text(bps):return f'{bps//100},{bps%100:02d}%'


class UnitEdit(MoneyEdit):
    def format_amount(self):
        if not self.text().strip():return
        try:self.setText(units_number(units(self.text())))
        except ValueError:pass


class PositionDialog(FormDialog):
    def __init__(self,service,row=None,parent=None):
        super().__init__('Editar posição' if row else 'Adicionar investimento',parent)
        self.service,self.row=service,row
        self.asset_class=ReadableComboBox()
        for key,title in CLASSES.items():self.asset_class.addItem(title,key)
        self.symbol=QLineEdit();self.symbol.setMaxLength(32);self.symbol.setPlaceholderText('Ex.: ITSA4, MXRF11 ou CDB-SOFISA')
        self.name=QLineEdit();self.name.setMaxLength(120)
        self.sector=QLineEdit();self.sector.setMaxLength(80);self.sector.setPlaceholderText('Ex.: Energia, Papel, Logística…')
        self.quantity=UnitEdit('0');self.average=UnitEdit('0');self.price=UnitEdit()
        self.balance=MoneyEdit();self.principal=MoneyEdit();self.reference=date_edit()
        self.include=QCheckBox('Incluir este ativo na simulação de aportes');self.include.setChecked(True)
        self.weight=QSpinBox();self.weight.setRange(1,100)
        self.notes=QPlainTextEdit();self.notes.setMaximumHeight(65)
        for title,control in [('Classe',self.asset_class),('Código',self.symbol),('Nome',self.name),('Setor / segmento',self.sector),('Quantidade atual',self.quantity),('Preço médio (R$)',self.average),('Preço de referência (R$)',self.price),('Saldo atual (R$)',self.balance),('Valor aplicado (R$)',self.principal),('Data de referência',self.reference),('Novos aportes',self.include),('Peso dentro da classe',self.weight),('Observações',self.notes)]:self.form.addRow(title,control)
        note=label('Peso 1 divide o objetivo igualmente entre os ativos da classe. Peso 2 dá o dobro de participação desejada. Quantidade zero cria um ativo para acompanhar. Valores são em reais.','subtitle');note.setWordWrap(True);self.form.addRow(note)
        if row:
            self.asset_class.setCurrentIndex(self.asset_class.findData(row['asset_class']))
            for control,key in ((self.symbol,'symbol'),(self.name,'name'),(self.sector,'sector')):control.setText(row[key])
            self.quantity.setText(units_number(row['quantity_units']));self.average.setText(units_number(row['average_units']))
            self.price.setText(units_number(row['price_units']) if row['price_units'] is not None else '')
            self.balance.setText(number(row['balance_cents']) if row['balance_cents'] is not None else '')
            self.principal.setText(number(row['principal_cents']) if row['principal_cents'] is not None else '')
            from PySide6.QtCore import QDate
            self.reference.setDate(QDate.fromString((row['price_as_of'] or row['checked_at'] or date.today().isoformat())[:10],'yyyy-MM-dd'))
            self.include.setChecked(bool(row['in_plan']));self.weight.setValue(row['weight']);self.notes.setPlainText(row['notes'])
        self.initial_reference=date_text(self.reference)
        if row and row['opening_quantity_units'] is not None:
            for control in (self.quantity,self.average,self.asset_class):control.setEnabled(False)
            hint=label('Quantidade e preço médio calculados pelas compras/vendas. Para corrigir o saldo anterior ao histórico, use Lançamentos → Posição inicial.','hint');hint.setWordWrap(True);self.form.addRow(hint)
        if row and row['opening_balance_cents'] is not None:
            for control in (self.balance,self.principal,self.asset_class):control.setEnabled(False)
            hint=label('Saldo e custo calculados pelo histórico. Use Aplicação, Resgate ou Atualizar saldo. Para corrigir a posição anterior, use Lançamentos → Posição inicial.','hint');hint.setWordWrap(True);self.form.addRow(hint)
        self.asset_class.currentIndexChanged.connect(self.update_fields);self.update_fields()

    def update_fields(self):
        fixed=self.asset_class.currentData()=='renda_fixa'
        for control in (self.quantity,self.average,self.price):self.form.setRowVisible(control,not fixed)
        for control in (self.balance,self.principal):self.form.setRowVisible(control,fixed)

    def save(self):
        fixed=self.asset_class.currentData()=='renda_fixa'
        price=None if fixed or not self.price.text().strip() else units(self.price.text())
        changed=not self.row or price!=self.row['price_units'] or date_text(self.reference)!=self.initial_reference or fixed
        fields=dict(symbol=self.symbol.text(),name=self.name.text(),asset_class=self.asset_class.currentData(),sector=self.sector.text(),
                    quantity_units=0 if fixed else units(self.quantity.text()),average_units=0 if fixed else units(self.average.text()),price_units=price,
                    balance_cents=cents(self.balance.text()) if fixed and self.balance.text().strip() else None,
                    principal_cents=cents(self.principal.text()) if fixed and self.principal.text().strip() else None,
                    price_as_of=date_text(self.reference) if changed else self.row['price_as_of'],
                    checked_at=None if changed else self.row['checked_at'],price_source='Informado por você' if changed else self.row['price_source'],
                    in_plan=self.include.isChecked(),weight=self.weight.value(),notes=self.notes.toPlainText())
        self.service.save(fields,ident=self.row['id'] if self.row else None,expected_revision=self.row['revision'] if self.row else None)


class AllocationChart(QWidget):
    def __init__(self):super().__init__();self.values={};self.setMinimumHeight(230)
    def set_values(self,values):self.values=values;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);total=sum(self.values.values())
        shares=dict(zip(CLASSES,split_cents(10000,[self.values.get(k,0) for k in CLASSES]))) if total else {k:0 for k in CLASSES}
        for index,(key,title) in enumerate(CLASSES.items()):
            y=index*37;p.setPen(QColor(colors()['muted']))
            p.drawText(QRectF(0,y,130,23),title)
            value=self.values.get(key,0)
            caption='Valores ocultos' if active() else brl(value)+' · '+percent_text(shares[key])
            p.drawText(QRectF(140,y,self.width()-140,23),Qt.AlignmentFlag.AlignRight,caption)
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(colors()['track']));p.drawRoundedRect(QRectF(0,y+25,self.width(),5),2,2)
            if total and not active():
                p.setBrush(QColor(CLASS_COLORS[key]));p.drawRoundedRect(QRectF(0,y+25,self.width()*value/total,5),2,2)


class ImportDialog(QDialog):
    def __init__(self,preview,parent=None):
        super().__init__(parent);self.preview=preview;self.setWindowTitle('Conferir carteira do Radar');self.resize(850,530)
        layout=QVBoxLayout(self);note=label(preview['source']+'\n'+preview['note'],'hint');note.setWordWrap(True);layout.addWidget(note)
        self.table=table(['IMPORTAR','ATIVO','CLASSE','QUANTIDADE','PREÇO MÉDIO','SALDO INFORMADO'])
        fill_table(self.table,[(i,['',r['values']['symbol'],CLASSES[r['values']['asset_class']],quantity_text(r['values']['quantity_units']),price_text(r['values']['average_units']),brl(r['values']['balance_cents']) if r['values']['balance_cents'] is not None else '—']) for i,r in enumerate(preview['rows'])])
        for index,row in enumerate(preview['rows']):
            item=self.table.item(index,0);item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable);item.setCheckState(Qt.CheckState.Checked if row['selected'] else Qt.CheckState.Unchecked)
        layout.addWidget(self.table)
        self.overwrite=QCheckBox('Atualizar também as posições já cadastradas com os dados deste arquivo');layout.addWidget(self.overwrite)
        info=label('Confira quantidades e datas. Referências antigas de renda fixa vêm desmarcadas. A importação não altera contas, lançamentos ou baixas.','subtitle');info.setWordWrap(True);layout.addWidget(info)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('Importar selecionados');buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Cancelar')
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)
    def selected(self):return [r['values'] for i,r in enumerate(self.preview['rows']) if self.table.item(i,0).checkState()==Qt.CheckState.Checked]


class InvestmentsPage(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.service=InvestmentService(window.service.db);self.snapshot=None;self.loading=False;self.quote_running=False
        self.layout=QVBoxLayout(self);self.layout.setContentsMargins(0,0,0,0);self.layout.setSpacing(16)
        self.metrics_layout=QGridLayout();self.metrics_layout.setSpacing(12)
        self.metrics=[Metric('PATRIMÔNIO INFORMADO','Posições com preço/saldo de referência',icon_name='Investimentos'),Metric('CUSTO INFORMADO','Valores de aquisição cadastrados'),Metric('DIFERENÇA VS. CUSTO','Não inclui proventos, taxas ou impostos','positive')]
        for i,m in enumerate(self.metrics):self.metrics_layout.addWidget(m,0,i)
        self.layout.addLayout(self.metrics_layout)
        self.status=label('','hint');self.status.setWordWrap(True);self.layout.addWidget(self.status)
        self.tabs=QTabWidget();self.layout.addWidget(self.tabs)
        carteira=QWidget();body=QVBoxLayout(carteira);body.setContentsMargins(0,8,0,0);body.setSpacing(12);body.setAlignment(Qt.AlignmentFlag.AlignTop);self.tabs.addTab(carteira,'Minha carteira')
        actions=QHBoxLayout();actions.addWidget(button('+ Adicionar ativo',lambda:self.edit_position(False),True));actions.addWidget(button('Editar',lambda:self.edit_position(True)));actions.addWidget(button('Excluir',self.remove_position));actions.addStretch()
        actions.insertWidget(3,button('Importar…',self.import_radar))
        self.quote_button=button('Atualizar cotações',self.update_quotes,True);actions.addWidget(self.quote_button);body.addLayout(actions)
        self.quote_status=label('Consulta de preços públicos de fechamento da brapi. Seus saldos e quantidades não são enviados.','subtitle');self.quote_status.setWordWrap(True);body.addWidget(self.quote_status)
        self.positions=table(['ATIVO','CLASSE','SETOR','QUANTIDADE','PREÇO MÉDIO','REFERÊNCIA','VALOR','DIFERENÇA','APORTES','ATUALIZAÇÃO'])
        self.positions.setFixedHeight(315);self.positions.cellDoubleClicked.connect(lambda *_:self.edit_position(True));body.addWidget(self.positions)
        from horizonte.ui.portfolio_charts import PortfolioCharts
        self.portfolio_charts=PortfolioCharts(self.service.db);body.addWidget(self.portfolio_charts)
        self.chart=AllocationChart();self.chart.hide()
        imported,import_body=card('Radar de investimentos')
        import_note=label('A carteira pode vir de um arquivo preparado a partir do Radar. O Horizonte não lê novas mensagens do ChatGPT automaticamente.','subtitle');import_note.setWordWrap(True);import_body.addWidget(import_note)
        imports=QHBoxLayout();imports.addWidget(button('Importar carteira do Radar…',self.import_radar));self.radar_button=button('Abrir meu Radar',self.open_radar);imports.addWidget(self.radar_button);imports.addStretch();import_body.addLayout(imports)
        self.import_status=label('','subtitle');self.import_status.setWordWrap(True);import_body.addWidget(self.import_status);body.addWidget(imported)
        self.create_planning()
        sectors=QWidget();sectors_layout=QVBoxLayout(sectors);sectors_layout.setContentsMargins(0,8,0,0)
        note=label('Os setores são os que você informou em cada ativo. Posições com quantidade zero ficam separadas para acompanhamento.','subtitle');note.setWordWrap(True);sectors_layout.addWidget(note)
        self.sectors=table(['CLASSE','SETOR / SEGMENTO','EM CARTEIRA','A ACOMPANHAR','VALOR','% DA CARTEIRA']);self.sectors.setMinimumHeight(360);sectors_layout.addWidget(self.sectors)
        self.tabs.addTab(sectors,'Setores')
        from horizonte.ui.investment_history import InvestmentHistory
        self.history=InvestmentHistory(self);self.tabs.addTab(self.history,'Lançamentos')
        operations=QHBoxLayout();operations.addWidget(button('+ Registrar compra / venda',self.history.add,True));operations.addWidget(button('Ver lançamentos',self.show_history));operations.addStretch();body.insertLayout(0,operations)
        self.positions.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu);self.positions.customContextMenuRequested.connect(self.position_menu)
        self.layout.addStretch()
        self.quote_queue=queue.SimpleQueue();self.timer=QTimer(self);self.timer.setInterval(200);self.timer.timeout.connect(self.poll_quotes)

    def create_planning(self):
        page=QWidget();body=QVBoxLayout(page);body.setContentsMargins(0,8,0,0);body.setSpacing(14);body.setAlignment(Qt.AlignmentFlag.AlignTop);self.tabs.addTab(page,'Planejar meu aporte')
        self.plan_config=QWidget();config=QVBoxLayout(self.plan_config);config.setContentsMargins(0,0,0,0);config.setSpacing(14)
        self.plan_result=QWidget();results=QVBoxLayout(self.plan_result);results.setContentsMargins(0,0,0,0);results.setSpacing(14)
        self.plan_sections=QGridLayout();self.plan_sections.setSpacing(18);body.addLayout(self.plan_sections)
        box,layout=card('1. Seus percentuais por classe')
        self.target_grid=QGridLayout();self.target_grid.setSpacing(10);self.targets={}
        for i,(key,title) in enumerate(CLASSES.items()):
            spin=QDoubleSpinBox();spin.setRange(0,100);spin.setDecimals(2);spin.setSuffix(' %');spin.setKeyboardTracking(False);spin.setAccessibleName('Percentual desejado em '+title)
            spin.valueChanged.connect(self.target_changed);self.targets[key]=spin
            self.target_grid.addWidget(label(title),i//3*2,i%3);self.target_grid.addWidget(spin,i//3*2+1,i%3)
        layout.addLayout(self.target_grid);self.target_note=label('','subtitle');self.target_note.setWordWrap(True);layout.addWidget(self.target_note)
        controls=QHBoxLayout();controls.addWidget(button('Salvar percentuais',self.save_targets,True));controls.addWidget(button('Descartar prévia',self.load_targets));controls.addStretch();layout.addLayout(controls);config.addWidget(box)
        box,layout=card('2. Quanto você quer investir?')
        first=QHBoxLayout();self.mode=ReadableComboBox();self.mode.addItem('Informar valor em reais','value');self.mode.addItem('Percentual da sobra','surplus')
        self.amount=MoneyEdit('0,00');self.amount.setMaximumWidth(175);self.percent=QDoubleSpinBox();self.percent.setRange(0,100);self.percent.setDecimals(2);self.percent.setValue(60);self.percent.setSuffix(' %');self.percent.setMaximumWidth(130)
        first.addWidget(self.mode,1);first.addWidget(self.amount);first.addWidget(self.percent);layout.addLayout(first)
        second=QHBoxLayout();self.reference=date_edit(self.window.period()[0]);self.reference.setDisplayFormat('MM/yyyy');self.half=ReadableComboBox()
        for text,key in [('Dia 15 · 1ª quinzena','15'),('Dia 30 · 2ª quinzena','30'),('Total do mês','total')]:self.half.addItem(text,key)
        second.addWidget(label('Mês'));second.addWidget(self.reference);second.addWidget(self.half,1);layout.addLayout(second)
        self.surplus_note=label('','subtitle');self.surplus_note.setWordWrap(True);layout.addWidget(self.surplus_note)
        simulation=QHBoxLayout();simulation.addWidget(button('Simular onde aportar',self.simulate,True));self.csv_button=button('Exportar simulação CSV',self.export_plan);self.csv_button.setEnabled(False);simulation.addWidget(self.csv_button);simulation.addStretch();layout.addLayout(simulation);config.addWidget(box)
        self.plan_note=label('Defina as metas e o aporte para ver a divisão em reais.','hint');self.plan_note.setWordWrap(True);results.addWidget(self.plan_note)
        self.class_plan=table(['CLASSE','VALOR ATUAL','% ATUAL','% DESEJADO','NOVO APORTE','APÓS APORTE']);self.class_plan.setFixedHeight(330);results.addWidget(self.class_plan)
        self.asset_plan=table(['DESTINO','CLASSE','SEPARAR','QUANTIDADE ESTIMADA','COMPRA ESTIMADA','FICA RESERVADO']);self.asset_plan.setFixedHeight(280);results.addWidget(self.asset_plan)
        note=label('A simulação prioriza classes abaixo da meta, sem vender as demais. Dentro da classe, usa os ativos que você selecionou e seus pesos. A estimativa de cotas usa o preço de referência; sobras que não compram uma cota ficam reservadas. Nenhuma ordem ou movimentação é criada.','subtitle');note.setWordWrap(True);results.addWidget(note)
        for control in (self.mode,self.half):control.currentIndexChanged.connect(self.input_changed)
        self.amount.textChanged.connect(self.invalidate);self.percent.valueChanged.connect(self.input_changed);self.reference.dateChanged.connect(self.input_changed)
        self.plan_wide=None;self.arrange_plan(False);self.load_targets();self.input_changed()

    def arrange_plan(self,wide):
        if self.plan_wide==wide:return
        self.plan_sections.removeWidget(self.plan_config);self.plan_sections.removeWidget(self.plan_result)
        self.plan_sections.addWidget(self.plan_config,0,0,alignment=Qt.AlignmentFlag.AlignTop)
        self.plan_sections.addWidget(self.plan_result,0 if wide else 1,1 if wide else 0,alignment=Qt.AlignmentFlag.AlignTop)
        self.plan_sections.setColumnStretch(0,1);self.plan_sections.setColumnStretch(1,2 if wide else 0);self.plan_wide=wide

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'plan_wide'):self.arrange_plan(self.width()>=1450)

    def target_changed(self,*_):
        if self.loading:return
        values=self.draft_targets();total=sum(values.values())
        self.target_note.setText('Total: '+percent_text(total)+(' · Prévia não salva. Salve e confirme para usar.' if values!=self.service.strategy() else ' · Percentuais salvos.'))
        self.invalidate()

    def draft_targets(self):return {k:int(Decimal(str(c.value()))*100) for k,c in self.targets.items()}
    def load_targets(self):
        self.loading=True
        try:
            values=self.service.strategy() or {k:0 for k in CLASSES}
            for k,c in self.targets.items():c.setValue(values[k]/100)
        finally:self.loading=False
        self.target_changed()
    def save_targets(self):
        for c in self.targets.values():c.interpretText()
        values=self.draft_targets()
        try:self.service.validate_targets(values)
        except ValueError as exc:error_message(self,exc);return
        text='Salvar esta divisão?\n\n'+'\n'.join(CLASSES[k]+': '+percent_text(v) for k,v in values.items())
        if question(self,'Confirmar percentuais de investimentos',text) is not True:return
        try:self.service.save_strategy(values);self.load_targets()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def input_changed(self,*_):
        surplus=self.mode.currentData()=='surplus';self.amount.setVisible(not surplus);self.percent.setVisible(surplus)
        self.reference.setEnabled(surplus);self.half.setEnabled(surplus)
        if surplus:
            data=PlanningService(self.window.service).overview(date_text(self.reference),scope=self.half.currentData(),linked=False,generate=False)
            available=max(0,data['projected']);bps=int(Decimal(str(self.percent.value()))*100)
            contribution=(available*bps+5000)//10000
            self.surplus_note.setText('Sobra da seleção: '+brl(data['projected'])+' · '+percent_text(bps)+' para investir: '+brl(contribution)+'. Quinzenas independentes; o restante do sistema não é alterado.')
        else:self.surplus_note.setText('Informe apenas o dinheiro que deseja destinar a este aporte. As metas de classe não modificam Guardar e aproveitar.')
        self.invalidate()

    def contribution(self):
        if self.mode.currentData()=='value':return cents(self.amount.text())
        data=PlanningService(self.window.service).overview(date_text(self.reference),scope=self.half.currentData(),linked=False,generate=False)
        return (max(0,data['projected'])*int(Decimal(str(self.percent.value()))*100)+5000)//10000

    def invalidate(self,*_):
        self.snapshot=None
        if hasattr(self,'csv_button'):self.csv_button.setEnabled(False)
        if hasattr(self,'class_plan'):self.class_plan.setRowCount(0);self.asset_plan.setRowCount(0)
        if hasattr(self,'plan_note'):self.plan_note.setText('Simule para atualizar os valores com a carteira e os percentuais salvos.')

    def simulate(self):
        try:
            if self.draft_targets()!=self.service.strategy():raise ValueError('Salve e confirme os percentuais, ou descarte a prévia, antes de simular.')
            data=self.service.simulate(self.contribution())
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc);return
        self.snapshot=data;total=data['portfolio']['total']
        fill_table(self.class_plan,[(i,[r['name'],brl(r['current']),'••••' if active() else percent_text(data['portfolio']['percent_bps'][r['key']]),percent_text(r['target_bps']),brl(r['amount']),brl(r['after'])]) for i,r in enumerate(data['classes'])])
        fill_table(self.asset_plan,[(i,[r['symbol'],CLASSES[r['asset_class']],brl(r['amount']),quantity_text(r['quantity']) if r['quantity'] is not None else 'Valor em reais / preço a conferir',brl(r['used']) if r['used'] is not None else '—',brl(r['residual'])]) for i,r in enumerate(data['assets'])])
        self.plan_note.setText('Aporte: '+brl(data['aporte'])+' · Carteira de referência: '+brl(total)+' · Após o aporte: '+brl(data['after'])+'. Distribuição matemática conforme suas metas, não uma análise da qualidade dos ativos.')
        self.csv_button.setEnabled(True)
        if self.window.stack.currentIndex()==9:self.window.stack.currentWidget().ensureWidgetVisible(self.plan_note,0,12)

    def refresh(self):
        data=self.service.portfolio();self.rows=data['rows']
        self.metrics[0].set_value(data['total']);self.metrics[1].set_value(data['cost'])
        self.metrics[2].set_value(sum(r['result'] or 0 for r in data['rows']))
        owned=[r for r in data['rows'] if r['owned']]
        incomplete_comparison=any(r['result'] is None for r in owned)
        self.metrics[2].heading.setText('DIFERENÇA PARCIAL' if incomplete_comparison else 'DIFERENÇA VS. CUSTO')
        self.metrics[2].note.setText('Somente posições com custo e preço conhecidos; inclui custos das compras. Sem proventos ou impostos.' if incomplete_comparison else 'Inclui custos das compras registradas; sem proventos ou impostos')
        for metric,field in ((self.metrics[0],'value'),(self.metrics[1],'cost'),(self.metrics[2],'result')):
            if owned and all(r[field] is None for r in owned):
                metric.value.setText('—');metric.value.setToolTip('Referências insuficientes para este total.')
        self.metrics[0].heading.setText('PATRIMÔNIO INFORMADO' if data['complete'] else 'PATRIMÔNIO PARCIAL')
        text='Sem cotação/saldo: '+', '.join(data['missing'])+'. Atualize antes de simular.' if data['missing'] else 'Carteira independente do caixa. Confira preços, datas e se todas as suas posições estão cadastradas.'
        try:excluded=json.loads(self.service.db.get_setting('investments_excluded_symbols','[]'))
        except ValueError:excluded=[]
        known={r['symbol'] for r in data['rows']}
        pending=[s for s in excluded if isinstance(s,str) and s not in known] if isinstance(excluded,list) else []
        if pending:text+=' Não incluídos do arquivo: '+', '.join(pending)+'. A simulação considera apenas a carteira cadastrada.'
        self.status.setText(text)
        values=[]
        for r in data['rows']:
            updated=r['checked_at'] or r['price_as_of']
            stamp=display_date(updated[:10]) if updated else 'Sem referência'
            values.append((r['id'],[r['symbol']+(' · acompanhar' if not r['owned'] else ''),CLASSES[r['asset_class']],r['sector'],quantity_text(r['quantity_units']) if r['asset_class']!='renda_fixa' else 'Saldo informado',price_text(r['average_units']) if r['asset_class']!='renda_fixa' else '—',price_text(r['price_units']),brl(r['value']) if r['value'] is not None else 'Sem cotação/saldo',brl(r['result']) if r['result'] is not None else '—','Sim · peso '+str(r['weight']) if r['in_plan'] else 'Não',stamp]))
        fill_table(self.positions,values)
        if not self.quote_running:
            consultations=[r['checked_at'] for r in data['rows'] if r['checked_at']]
            if consultations:
                stamp=datetime.fromisoformat(max(consultations)).astimezone().strftime('%d/%m/%Y %H:%M')
                self.quote_status.setText('Última consulta: '+stamp+' · Preços de fechamento da brapi; data do pregão não informada. Renda fixa: saldo manual.')
        for index,row in enumerate(data['rows']):
            self.positions.item(index,9).setToolTip((row['price_source'] or 'Sem preço/saldo informado')+'\nConsulta: '+(row['checked_at'] or 'Não consultado')+'\nData do preço: '+(row['price_as_of'] or 'Não informada pela fonte'))
        self.chart.set_values(data['classes'])
        self.portfolio_charts.refresh(data)
        groups={}
        for r in data['rows']:
            key=(r['asset_class'],r['sector'] or 'Sem setor definido')
            group=groups.setdefault(key,dict(owned=[],watch=[],value=0))
            group['owned' if r['owned'] else 'watch'].append(r['symbol']);group['value']+=r['value'] or 0
        fill_table(self.sectors,[(i,[CLASSES[k[0]],k[1],', '.join(g['owned']) or '—',', '.join(g['watch']) or '—',brl(g['value']),'••••' if active() else percent_text(g['value']*10000//data['total'] if data['total'] else 0)]) for i,(k,g) in enumerate(sorted(groups.items()))])
        source=self.service.db.get_setting('investments_import_source')
        stamp=self.service.db.get_setting('investments_imported_at')
        self.import_status.setText(('Última importação: '+source+' · '+display_date(stamp[:10]) if stamp else 'Nenhuma carteira importada. Você também pode cadastrar seus ativos manualmente.'))
        self.radar_button.setVisible(bool(self.service.db.get_setting('investments_radar_url')))
        difference=sum(r['result'] or 0 for r in data['rows'])
        value=self.metrics[2].value;value.setObjectName('negative' if difference<0 else 'positive');value.style().unpolish(value);value.style().polish(value)
        if getattr(self,'saved_targets',None)!=self.service.strategy():self.load_targets()
        self.saved_targets=self.service.strategy();self.input_changed();self.history.refresh()

    def show_history(self):
        self.history.select_position(selected_id(self.positions))

    def position_menu(self,point):
        item=self.positions.itemAt(point)
        if item is None:return
        self.positions.setCurrentCell(item.row(),0);ident=selected_id(self.positions);row=self.service.get(ident)
        menu=QMenu(self)
        if row['asset_class']=='renda_fixa':
            menu.addAction('Registrar aplicação',lambda:self.history.add(position=row,operation='buy'))
            menu.addAction('Registrar resgate',lambda:self.history.add(position=row,operation='sell'))
            menu.addAction('Atualizar saldo pelo extrato',lambda:self.history.add(position=row,operation='balance'))
            menu.addAction('Ver lançamentos',lambda:self.history.select_position(ident));menu.addSeparator()
        else:
            menu.addAction('Registrar compra',lambda:self.history.add(position=row,operation='buy'))
            menu.addAction('Registrar venda',lambda:self.history.add(position=row,operation='sell'))
            menu.addAction('Ver lançamentos',lambda:self.history.select_position(ident))
            menu.addSeparator()
        menu.addAction('Editar cadastro',lambda:self.edit_position(True))
        menu.exec(self.positions.viewport().mapToGlobal(point))

    def edit_position(self,editing):
        row=None
        if editing:
            ident=selected_id(self.positions)
            if ident is None:QMessageBox.information(self,'Selecione um ativo','Clique na posição que deseja editar.');return
            row=self.service.get(ident)
        if PositionDialog(self.service,row,self).exec():self.window.refresh()

    def remove_position(self):
        ident=selected_id(self.positions)
        if ident is None:QMessageBox.information(self,'Selecione um ativo','Clique na posição que deseja excluir.');return
        row=self.service.get(ident)
        if question(self,'Excluir posição','Excluir '+row['symbol']+' desta carteira? Esta ação não vende o ativo nem altera contas do Horizonte.') is not True:return
        try:self.service.remove(ident,row['revision']);self.window.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def import_radar(self):
        path,_=QFileDialog.getOpenFileName(self,'Arquivo de carteira preparado do Radar','','Carteira JSON (*.json)')
        if not path:return
        try:
            with open(path,'rb') as stream:preview=read_import(stream.read(131073))
            dialog=ImportDialog(preview,self)
            if not dialog.exec():return
            records=dialog.selected()
            if not records:raise ValueError('Marque ao menos uma posição para importar.')
            if dialog.overwrite.isChecked() and question(self,'Confirmar atualização','Substituir as posições existentes pelos dados históricos selecionados? Confira quantidades e datas antes de continuar.') is not True:return
            with self.service.db.transaction():
                result=self.service.import_positions(records,update_existing=dialog.overwrite.isChecked(),source=preview['source'])
                selected={r['symbol'] for r in records}
                self.service.db.set_setting('investments_excluded_symbols',json.dumps([r['values']['symbol'] for r in preview['rows'] if r['values']['symbol'] not in selected]))
                if preview.get('source_url'):self.service.db.set_setting('investments_radar_url',preview['source_url'])
            self.window.refresh()
            QMessageBox.information(self,'Carteira importada',f'{result[0]} adicionadas, {result[1]} atualizadas e {result[2]} existentes preservadas. Atualize as cotações e confira o saldo da renda fixa antes de simular.')
        except (ValueError,sqlite3.Error,OSError) as exc:error_message(self,exc)

    def open_radar(self):
        url=self.service.db.get_setting('investments_radar_url')
        if re.fullmatch(r'https://chatgpt\.com/c/[0-9a-fA-F-]{36}',url):QDesktopServices.openUrl(QUrl(url))

    def update_quotes(self):
        if self.quote_running:return
        rows=self.service.all();symbols=[r['symbol'] for r in rows if r['asset_class']!='renda_fixa' and re.fullmatch(r'[A-Z]{4,6}\d{1,2}',r['symbol'])]
        if not symbols:QMessageBox.information(self,'Cotações','Cadastre ao menos uma ação, FII, ETF ou BDR da B3. Renda fixa e preços no exterior podem ser informados manualmente em reais.');return
        self.quote_baseline={r['id']:r['revision'] for r in rows};self.quote_running=True;self.quote_button.setEnabled(False)
        self.quote_status.setText('Consultando preços públicos de fechamento…');self.timer.start()
        destination_queue=self.quote_queue
        def run():
            try:destination_queue.put((True,fetch_quotes(symbols)))
            except Exception as exc:destination_queue.put((False,str(exc) if isinstance(exc,ValueError) else 'A consulta não pôde ser concluída. Os preços anteriores foram preservados.'))
        threading.Thread(target=run,daemon=True).start()

    def poll_quotes(self):
        try:ok,result=self.quote_queue.get_nowait()
        except queue.Empty:return
        self.timer.stop();self.quote_running=False;self.quote_button.setEnabled(True)
        try:
            if not ok:raise ValueError(result)
            changed,skipped=self.service.apply_quotes(result['quotes'],self.quote_baseline)
            self.refresh()
            text=f'{changed} preço(s) atualizado(s). Fonte: brapi · fechamento; data do pregão não informada.'
            if result['missing']:text+=' Sem preço: '+', '.join(result['missing'])+'. Os valores anteriores foram mantidos.'
            if skipped:text+=' Posições editadas durante a consulta foram preservadas: '+', '.join(skipped)+'.'
            self.quote_status.setText(text)
        except (ValueError,sqlite3.Error) as exc:self.quote_status.setText(str(exc))

    def export_plan(self):
        if self.snapshot is None:return
        if active() and question(self,'Exportar valores reais','O CSV conterá os valores reais, mesmo no modo privado. Deseja continuar?') is not True:return
        path,_=QFileDialog.getSaveFileName(self,'Salvar simulação de aporte','aporte-investimentos.csv','CSV (*.csv)')
        if not path:return
        try:
            with destination(path,'.csv') as temporary:
                with temporary.open('w',encoding='utf-8-sig',newline='') as stream:
                    writer=csv.writer(stream,delimiter=';');writer.writerow(['Destino','Classe','Separar R$','Quantidade estimada','Compra estimada R$','Fica reservado R$'])
                    for r in self.snapshot['assets']:
                        writer.writerow([csv_text(r['symbol']),CLASSES[r['asset_class']],number(r['amount']),units_number(r['quantity']) if r['quantity'] is not None else '',number(r['used']) if r['used'] is not None else '',number(r['residual'])])
                    writer.writerow(['TOTAL','',number(self.snapshot['aporte'])])
            QMessageBox.information(self,'Simulação exportada','O CSV foi salvo. Nenhuma compra ou movimentação foi criada.')
        except (ValueError,OSError) as exc:error_message(self,exc)
