"""Histórico e evolução dos aportes efetivamente registrados, sem preços fictícios."""
import csv,sqlite3
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor,QPainter
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QFileDialog,QMessageBox
from horizonte.investments import units_number
from horizonte.money import number
from horizonte.ui.widgets import Metric,ReadableComboBox,button,card,label,table,fill_table,selected_id,display_date
from horizonte.ui.privacy import active,brl
from horizonte.ui.theme import colors
from horizonte.ui.dialogs import error_message
from horizonte.ui.confirmations import question
from horizonte.ui.investment_trade_dialogs import InvestmentTradeDialog,OpeningPositionDialog
from horizonte.services.investment_trades import InvestmentTradeService
from horizonte.exporting import destination,csv_text


def operation_name(record):
    if record['operation']=='balance':return 'Saldo do extrato'
    if record.get('asset_class')=='renda_fixa':return 'Aplicação' if record['operation']=='buy' else 'Resgate'
    return 'Compra' if record['operation']=='buy' else 'Venda'


class TradeChart(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.months={};self.setMinimumHeight(220)

    def set_values(self,values):self.months=values;self.update()

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);pal=colors()
        p.setPen(QColor(pal['muted']))
        if active() or not self.months:
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Valores ocultos' if active() else 'Seu gráfico aparece após o primeiro lançamento.')
            return
        months=list(self.months.items())[-12:];maximum=max(max(r.values()) for _,r in months) or 1
        width=self.width()/len(months);bottom=self.height()-28;top=28
        for i,(month,values) in enumerate(months):
            center=(i+.5)*width;bar=min(52,width*.24)
            for j,(key,tone) in enumerate((('buy','positive'),('sell','accent'))):
                height=(bottom-top)*values[key]/maximum
                p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(pal[tone]))
                p.drawRoundedRect(QRectF(center+(j-1)*bar,bottom-height,max(2,bar-3),height),3,3)
            p.setPen(QColor(pal['muted']))
            p.drawText(QRectF(i*width,bottom+4,width,24),Qt.AlignmentFlag.AlignCenter,month[5:]+'/'+month[2:4])
            if width>=140:p.drawText(QRectF(i*width,0,width,24),Qt.AlignmentFlag.AlignCenter,'C '+brl(values['buy'])+' · V '+brl(values['sell']))


class InvestmentHistory(QWidget):
    def __init__(self,page):
        super().__init__();self.page=page;self.service=InvestmentTradeService(page.service.db);self.records=[]
        body=QVBoxLayout(self);body.setContentsMargins(0,8,0,0);body.setSpacing(14)
        intro=label('Novas compras são somadas à carteira. Para cadastrar compras antigas já incluídas no saldo, ajuste primeiro a Posição inicial. Quantidade e preço médio serão calculados pelo histórico.','hint');intro.setWordWrap(True);body.addWidget(intro)
        controls=QHBoxLayout();self.filter=ReadableComboBox();self.filter.setMinimumWidth(160)
        controls.addWidget(self.filter,1);controls.addWidget(button('+ Lançamento',self.add,True));controls.addWidget(button('Editar',self.edit));controls.addWidget(button('Excluir',self.remove));body.addLayout(controls)
        self.metrics=[Metric('COMPRAS REGISTRADAS','Inclui os custos informados','positive'),Metric('VENDAS LÍQUIDAS','Desconta os custos informados'),Metric('RESULTADO DAS VENDAS','Antes de impostos; somente vendas cadastradas','positive')]
        self.metrics_grid=QGridLayout();self.metrics_grid.setSpacing(12)
        for i,m in enumerate(self.metrics):self.metrics_grid.addWidget(m,0,i)
        body.addLayout(self.metrics_grid)
        box,chart_body=card('Aportes e vendas por mês');self.chart=TradeChart();chart_body.addWidget(self.chart)
        note=label('Verde: compras com custos · Azul: vendas líquidas. Até 12 meses com operações. Este gráfico mostra lançamentos cadastrados; posições iniciais sem histórico e variações de mercado ficam fora.','subtitle');note.setWordWrap(True);chart_body.addWidget(note);body.addWidget(box)
        self.note=label('','subtitle');self.note.setWordWrap(True);body.addWidget(self.note)
        self.table=table(['DATA','ATIVO','OPERAÇÃO','QUANTIDADE','PREÇO UNITÁRIO','CUSTOS','TOTAL','RESULTADO NA VENDA'])
        self.table.setFixedHeight(330);self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.table.cellDoubleClicked.connect(lambda *_:self.edit());body.addWidget(self.table)
        bottom=QHBoxLayout();bottom.addWidget(button('Posição inicial…',self.opening));bottom.addWidget(button('Exportar lançamentos CSV',self.export));bottom.addStretch();body.addLayout(bottom)
        self.filter.currentIndexChanged.connect(self.refresh)

    def refresh(self,*_):
        previous=self.filter.currentData();self.filter.blockSignals(True);self.filter.clear();self.filter.addItem('Todos os ativos',None)
        positions=self.service.positions.all()
        for p in positions:
            self.filter.addItem(p['symbol'],p['id'])
        index=self.filter.findData(previous);self.filter.setCurrentIndex(max(0,index));self.filter.blockSignals(False)
        data=self.service.summary(self.filter.currentData());self.records=data['records']
        for metric,key in zip(self.metrics,('buys','sales','realized')):metric.set_value(data[key])
        self.metrics[2].value.setObjectName('negative' if data['realized']<0 else 'positive')
        self.metrics[2].value.style().unpolish(self.metrics[2].value);self.metrics[2].value.style().polish(self.metrics[2].value)
        self.chart.set_values(data['months'])
        self.note.setText(str(len(self.records))+' lançamento(s) · ordem de cálculo: data e ordem de cadastro no mesmo dia. Excluir uma operação recalcula as posteriores.')
        mask=lambda value:'—' if value is None else '••••' if active() else units_number(value)
        price=lambda value:'—' if value is None else 'R$ ••••' if active() else 'R$ '+units_number(value,2)
        fill_table(self.table,[(r['id'],[display_date(r['traded_on']),r['symbol'],operation_name(r),mask(r['quantity_units']),price(r['price_units']),brl(r['fees_cents']),brl(r['total_cents']),brl(r['realized_cents']) if r['realized_cents'] is not None else '—']) for r in reversed(self.records)])

    def select_position(self,ident):
        self.filter.setCurrentIndex(max(0,self.filter.findData(ident)))
        self.page.tabs.setCurrentWidget(self)

    def add(self,*_,position=None,operation='buy'):
        if position is None and self.filter.currentData() is not None:position=self.service.positions.get(self.filter.currentData())
        if InvestmentTradeDialog(self.service.db,position,parent=self,operation=operation).exec():self.page.window.refresh()

    def edit(self):
        ident=selected_id(self.table)
        if ident is None:QMessageBox.information(self,'Selecione um lançamento','Selecione a compra ou venda que deseja editar.');return
        try:
            trade=self.service.get(ident);position=self.service.positions.get(trade['position_id'])
            if InvestmentTradeDialog(self.service.db,position,trade,self).exec():self.page.window.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def remove(self):
        ident=selected_id(self.table)
        if ident is None:QMessageBox.information(self,'Selecione um lançamento','Selecione a operação que deseja excluir.');return
        try:
            trade=self.service.get(ident);position=self.service.positions.get(trade['position_id'])
            if question(self,'Excluir lançamento','Excluir esta operação de '+position['symbol']+'? A quantidade e o preço médio serão recalculados. Se alguma venda ficar sem saldo, a exclusão será recusada.') is not True:return
            self.service.void(ident,trade_revision=trade['revision'],expected_revision=position['revision']);self.page.window.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def opening(self):
        ident=self.filter.currentData()
        if ident is None:QMessageBox.information(self,'Selecione um ativo','Escolha um ativo no filtro para consultar ou ajustar a posição inicial.');return
        p=self.service.positions.get(ident)
        if p['opening_quantity_units'] is None and p['opening_balance_cents'] is None:
            QMessageBox.information(self,'Posição inicial','Este ativo ainda não tem lançamentos. Ajuste a quantidade e o preço médio em Minha carteira → Editar.');return
        if OpeningPositionDialog(self.service,p,self).exec():self.page.window.refresh()

    def export(self):
        if active() and question(self,'Exportar valores reais','O CSV conterá os valores reais, mesmo no modo privado. Deseja continuar?') is not True:return
        path,_=QFileDialog.getSaveFileName(self,'Salvar histórico de investimentos','lancamentos-investimentos.csv','CSV (*.csv)')
        if not path:return
        try:
            with destination(path,'.csv') as temporary:
                with temporary.open('w',encoding='utf-8-sig',newline='') as stream:
                    writer=csv.writer(stream,delimiter=';');writer.writerow(['Data','Ativo','Operação','Quantidade','Preço R$','Custos R$','Total R$','Resultado venda R$','Observações'])
                    for r in self.records:writer.writerow([display_date(r['traded_on']),csv_text(r['symbol']),operation_name(r),units_number(r['quantity_units']) if r['quantity_units'] is not None else '',units_number(r['price_units'],2) if r['price_units'] is not None else '',number(r['fees_cents']),number(r['total_cents']),number(r['realized_cents']) if r['realized_cents'] is not None else '',csv_text(r['notes'])])
            QMessageBox.information(self,'Histórico exportado','Os lançamentos selecionados foram salvos no CSV.')
        except (ValueError,OSError) as exc:error_message(self,exc)
