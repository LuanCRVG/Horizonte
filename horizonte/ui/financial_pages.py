import sqlite3
from pathlib import Path
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QFileDialog,QHBoxLayout,QLineEdit,QMessageBox,QTabWidget,QVBoxLayout,QWidget
from horizonte.money import cents,number
from horizonte.ui.privacy import brl
from horizonte.services.budgets import BudgetService
from horizonte.services.reports import ReportFilters,ReportService
from horizonte.ui.dialogs import error_message
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.widgets import ExpenseBars,button,date_edit,date_text,display_date,fill_table,label,selected_id,table,MoneyEdit
from horizonte.ui.confirmations import question
from horizonte.ui.report_charts import MonthlyChart,BalanceChart
from horizonte.ui.fortnight_reports import FortnightReportPanel
from horizonte.ui.category_appearance import add_category_item, decorate_categories
from horizonte.ui.receipt_reports import ReceiptReportPanel


class BudgetsPage(QWidget):
    def __init__(self,window):
        super().__init__();self.window,self.service=window,BudgetService(window.service.db)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(16)
        hint=label('Defina o limite mensal por categoria. Pago usa a data real de pagamento; pendente usa o vencimento. Transferências e depósitos de desafios não são despesas.','hint')
        hint.setWordWrap(True);layout.addWidget(hint)
        bar=QHBoxLayout();self.category=QComboBox();self.category.setMinimumWidth(180)
        self.value=MoneyEdit();self.value.setPlaceholderText('Limite em R$');self.value.setMaximumWidth(160)
        bar.addWidget(self.category,1);bar.addWidget(self.value);bar.addWidget(button('Salvar limite',self.save,True));bar.addWidget(button('Remover',self.remove));layout.addLayout(bar)
        self.summary=label('','hint');self.summary.setWordWrap(True);layout.addWidget(self.summary)
        self.table=table(['CATEGORIA','ORÇADO','PAGO','PENDENTE','RESTANTE','APÓS PENDÊNCIAS','SITUAÇÃO'])
        self.table.setMinimumHeight(320);self.table.itemSelectionChanged.connect(self.select);layout.addWidget(self.table)
        note=label('Restante = orçamento − pago. Após pendências também reserva as contas ainda a pagar. Os totais desta página incluem apenas categorias com limite cadastrado.','subtitle')
        note.setWordWrap(True);layout.addWidget(note);layout.addStretch()
        self.rows=[]

    def refresh(self):
        selected=self.category.currentData();self.category.blockSignals(True);self.category.clear()
        for c in self.window.service.categories(kind='expense'):
            add_category_item(self.category,c,c['name']+(' (arquivada)' if c['archived'] else ''))
        self.category.setCurrentIndex(max(0,self.category.findData(selected)));self.category.blockSignals(False)
        self.rows=self.service.list(self.window.period()[0])
        fill_table(self.table,[(r['category_id'],[r['name'],brl(r['limit_cents']),brl(r['actual']),brl(r['pending']),brl(r['remaining']),brl(r['after_pending']),'⚠ Limite ultrapassado' if r['remaining']<0 else '⚠ Pendências excedem limite' if r['after_pending']<0 else 'Dentro do limite']) for r in self.rows])
        decorate_categories(self.table,self.rows,self.window.service.categories(),0)
        self.summary.setText('Limites: '+brl(sum(r['limit_cents'] for r in self.rows))+'  ·  Pago: '+brl(sum(r['actual'] for r in self.rows))+'  ·  Restante após pendências: '+brl(sum(r['after_pending'] for r in self.rows)))

    def select(self):
        ident=selected_id(self.table);row=next((r for r in self.rows if r['category_id']==ident),None)
        if row:
            self.category.setCurrentIndex(self.category.findData(ident));self.value.setText(number(row['limit_cents']))

    def save(self):
        try:
            if self.category.currentData() is None:raise ValueError('Cadastre uma categoria de despesa antes de criar o orçamento.')
            self.service.save(self.window.period()[0],self.category.currentData(),cents(self.value.text()));self.window.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def remove(self):
        ident=selected_id(self.table)
        if ident is None:QMessageBox.information(self,'Selecione um limite','Clique na categoria da tabela antes de remover.');return
        if question(self,'Remover limite','Remover somente o limite deste mês? Os lançamentos serão preservados.') is True:
            try:self.service.remove(self.window.period()[0],ident);self.window.refresh()
            except (ValueError,sqlite3.Error) as exc:error_message(self,exc)


class ReportsPage(QWidget):
    def __init__(self,window):
        super().__init__();self.window,self.service=window,ReportService(window.service.db);self.snapshot=None
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0)
        self.tabs=QTabWidget();outer.addWidget(self.tabs)
        self.fortnights=FortnightReportPanel(window);self.tabs.addTab(self.fortnights,'Planejamento por quinzena')
        movements=QWidget();self.tabs.addTab(movements,'Movimentações e gráficos')
        self.receipts=ReceiptReportPanel(window);self.tabs.addTab(self.receipts,'Pagamentos e comprovantes')
        layout=QVBoxLayout(movements);layout.setContentsMargins(0,14,0,0);layout.setSpacing(14)
        first=QHBoxLayout();first.setSpacing(4)
        self.start,self.end=date_edit(window.period()[0]),date_edit(window.period()[1]);self.basis=QComboBox()
        self.basis.addItem('Movimentação¹','movement');self.basis.addItem('Vencimento','due')
        first.addWidget(label('De'));first.addWidget(self.start);first.addWidget(label('até'));first.addWidget(self.end);first.addWidget(self.basis);first.addWidget(button('Gerar relatório',self.apply,True));first.addStretch();layout.addLayout(first)
        second=QHBoxLayout();self.account,self.category,self.status=QComboBox(),QComboBox(),QComboBox()
        self.status.addItem('Todas as situações',None);self.status.addItem('Realizados','paid');self.status.addItem('Pendentes','pending')
        for c in (self.account,self.category,self.status):second.addWidget(c,1)
        layout.addLayout(second)
        self.search=QLineEdit();self.search.setPlaceholderText('Buscar descrição ou observação no relatório…');layout.addWidget(self.search)
        self.applied=label('','subtitle');self.applied.setWordWrap(True);layout.addWidget(self.applied)
        self.totals=label('','hint');self.totals.setWordWrap(True);layout.addWidget(self.totals)
        export_bar=QHBoxLayout();self.csv=button('Exportar CSV',lambda:self.export('csv'));self.pdf=button('Exportar PDF',lambda:self.export('pdf'))
        export_bar.addWidget(self.csv);export_bar.addWidget(self.pdf);export_bar.addStretch();layout.addLayout(export_bar)
        self.table=table(['DATA¹','DESCRIÇÃO','TIPO','CATEGORIA','CONTA','SITUAÇÃO','PREVISTO','REALIZADO','PENDENTE'])
        self.table.setMinimumHeight(275);layout.addWidget(self.table)
        note=label('¹ Movimentação: pagamento para realizados e vencimento para pendentes. Previsto = realizado + pendente. Exportações são relatórios, não backups completos.','subtitle');note.setWordWrap(True);layout.addWidget(note)
        tabs=QTabWidget();self.monthly=MonthlyChart();self.balance=BalanceChart();self.expenses=ExpenseBars();self.expenses.setMinimumHeight(210)
        for title,chart,hint in [('Receitas e despesas',self.monthly,'Últimos 12 meses do período filtrado. Barras distinguem recebido, pago, a receber e a pagar.'),('Saldo realizado',self.balance,'Saldo da conta selecionada, incluindo histórico anterior e transferências. Este gráfico usa todas as categorias/situações e não inclui dinheiro pendente.'),('Despesas por categoria',self.expenses,'Até 5 categorias de despesas realizadas nos filtros selecionados.')]:
            panel=QWidget();body=QVBoxLayout(panel);note=label(hint,'subtitle');note.setWordWrap(True);body.addWidget(note);body.addWidget(chart);tabs.addTab(panel,title)
        layout.addWidget(tabs)
        for c in (self.account,self.category,self.status,self.basis):c.currentIndexChanged.connect(self.invalidate)
        self.start.dateChanged.connect(self.invalidate);self.end.dateChanged.connect(self.invalidate);self.search.textChanged.connect(self.invalidate)

    def invalidate(self,*_):
        self.csv.setEnabled(False);self.pdf.setEnabled(False);self.applied.setText('Filtros alterados. Gere o relatório para atualizar as linhas e os totais antes de exportar.')

    def month_changed(self):
        start,end=self.window.period()
        self.start.setDate(QDate.fromString(start,'yyyy-MM-dd'));self.end.setDate(QDate.fromString(end,'yyyy-MM-dd'))
        self.fortnights.invalidate()
        self.receipts.month_changed()

    def refresh(self):
        self.fortnights.refresh()
        self.receipts.refresh()
        for combo,records,title in ((self.account,self.window.service.accounts(),'Todas as contas'),(self.category,self.window.service.categories(),'Todas as categorias')):
            selected=combo.currentData();combo.blockSignals(True);combo.clear();combo.addItem(title,None)
            for r in records:
                suffix=(' (arquivada)' if r['archived'] else '')+(' · receita' if combo is self.category and r['kind']=='income' else ' · despesa' if combo is self.category else '')
                if combo is self.category:
                    add_category_item(combo,r,r['name']+suffix)
                else:
                    combo.addItem(r['name']+suffix,r['id'])
            combo.setCurrentIndex(max(0,combo.findData(selected)));combo.blockSignals(False)
        if date_text(self.start)<=date_text(self.end):self.apply()

    def apply(self):
        try:
            snapshot=self.service.build(ReportFilters(date_text(self.start),date_text(self.end),account_id=self.account.currentData(),category_id=self.category.currentData(),status=self.status.currentData(),basis=self.basis.currentData(),query=self.search.text()))
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc);return
        self.snapshot=snapshot;t=snapshot.totals
        self.applied.setText(f'{len(snapshot.rows)} lançamento(s) | '+snapshot.description)
        self.totals.setText(f"Realizado: receitas {brl(t['income_paid'])} · despesas {brl(t['expense_paid'])} · resultado {brl(t['result'])}\nPendente: a receber {brl(t['income_pending'])} · a pagar {brl(t['expense_pending'])}\nResultado previsto total (realizado + pendente): {brl(t['planned_result'])}")
        fill_table(self.table,[(r['id'],[display_date(r['due_date'] if snapshot.filters.basis=='due' else r['paid_date'] or r['due_date']),r['description'],'Receita' if r['kind']=='income' else 'Despesa',r['category_name'],r['account_name'],'Realizado' if r['status']=='paid' else 'Pendente',brl(r['amount_cents']),brl(r['amount_cents'] if r['status']=='paid' else 0),brl(r['amount_cents'] if r['status']=='pending' else 0)]) for r in snapshot.rows])
        categories=self.window.service.categories()
        decorate_categories(self.table,snapshot.rows,categories,3)
        self.monthly.set_values(snapshot.monthly);self.balance.set_values(snapshot.balances)
        self.expenses.set_values(snapshot.categories,{c['name']:c['color'] for c in categories if c['kind']=='expense'})
        self.csv.setEnabled(True);self.pdf.setEnabled(True)

    def export(self,extension):
        if self.snapshot is None:return
        path,_=QFileDialog.getSaveFileName(self,'Exportar relatório',f'Horizonte-{self.snapshot.filters.start}-{self.snapshot.filters.end}.{extension}',f'Relatório (*.{extension})')
        if not path:return
        path=Path(path)
        if path.suffix.lower()!='.'+extension:path=path.with_name(path.name+'.'+extension)
        try:
            from horizonte.exporting import export_csv,export_pdf
            (export_csv if extension=='csv' else export_pdf)(self.snapshot,path)
            QMessageBox.information(self,'Relatório exportado','Arquivo concluído:\n'+str(path)+'\n\nPara guardar todos os dados, use o backup em Configurações.')
        except (ValueError,OSError) as exc:error_message(self,exc)
