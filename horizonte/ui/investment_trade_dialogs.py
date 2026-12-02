"""Formulários de operações reais registradas pelo usuário na carteira local."""
import uuid
from datetime import date
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QPlainTextEdit
from horizonte.investments import CLASSES,units,units_number,valuation
from horizonte.money import cents,number
from horizonte.ui.widgets import ReadableComboBox,MoneyEdit,date_edit,date_text,label
from horizonte.ui.dialogs import FormDialog
from horizonte.ui.privacy import active,brl
from horizonte.services.investment_trades import InvestmentTradeService


def quantity(value):return '••••' if active() else units_number(value)


class InvestmentTradeDialog(FormDialog):
    def __init__(self,db,position=None,trade=None,parent=None,operation='buy'):
        from horizonte.ui.investments import UnitEdit
        super().__init__('Editar lançamento' if trade else 'Adicionar lançamento',parent)
        self.service=InvestmentTradeService(db);self.trade=trade;self.request_key=uuid.uuid4().hex
        from horizonte.services.fixed_income import FixedIncomeService
        self.fixed_service=FixedIncomeService(db)
        self.positions=self.service.positions.all();self.position=None
        self.operation=ReadableComboBox();self.operation.addItem('Compra','buy');self.operation.addItem('Venda','sell')
        self.operation.addItem('Atualizar saldo','balance')
        self.operation.setCurrentIndex(self.operation.findData(trade['operation'] if trade else operation))
        self.asset_class=ReadableComboBox()
        for key,title in CLASSES.items():
            self.asset_class.addItem(title,key)
        self.asset=ReadableComboBox();self.asset.setEditable(True);self.asset.lineEdit().setMaxLength(32)
        self.asset.lineEdit().setPlaceholderText('Selecione ou digite o código do novo ativo')
        self.day=date_edit(trade['traded_on'] if trade else None);self.day.setMaximumDate(QDate.currentDate())
        self.quantity=UnitEdit(units_number(trade['quantity_units']) if trade and trade.get('quantity_units') is not None else '1')
        self.price=UnitEdit(units_number(trade['price_units']) if trade and trade.get('price_units') is not None else '')
        self.cash_amount=MoneyEdit(number(trade['amount_cents']) if trade and 'amount_cents' in trade else '')
        self.cash_principal=MoneyEdit(number(trade['principal_cents']) if trade and 'principal_cents' in trade else '')
        self.fees=MoneyEdit(number(trade['fees_cents']) if trade else '0,00')
        self.notes=QPlainTextEdit(trade['notes'] if trade else '');self.notes.setMaximumHeight(64)
        self.total=label('','periodValue');self.total.setWordWrap(True)
        self.preview=label('','hint');self.preview.setWordWrap(True)
        self.initial_note=label('','subtitle');self.initial_note.setWordWrap(True)
        for title,widget in [('Operação',self.operation),('Tipo de ativo',self.asset_class),('Ativo',self.asset),('Data da transação',self.day),('Quantidade',self.quantity),('Preço unitário (R$)',self.price),('Valor aplicado / resgate bruto / saldo (R$)',self.cash_amount),('Custo/principal resgatado (R$)',self.cash_principal),('Custos e impostos informados (R$)',self.fees),('Observações',self.notes),('Total da operação',self.total)]:self.form.addRow(title,widget)
        self.form.addRow(self.initial_note);self.form.addRow(self.preview)
        note=label('Registra uma operação já realizada, sem executar ordens ou alterar suas contas. Em renda fixa, confirme saldo, custo/principal do resgate e custos/IR/IOF no extrato. Atualizar saldo registra o valor observado; não estima juros.','subtitle');note.setWordWrap(True);self.form.addRow(note)
        self.save_button.setText('Salvar alteração' if trade else 'Adicionar lançamento')
        if position:self.asset_class.setCurrentIndex(self.asset_class.findData(position['asset_class']))
        self.populate_assets(position['symbol'] if position else '')
        if trade:self.asset_class.setEnabled(False);self.asset.setEnabled(False)
        self.asset_class.currentIndexChanged.connect(lambda *_:self.populate_assets())
        self.asset.currentTextChanged.connect(self.asset_changed)
        self.operation.currentIndexChanged.connect(self.update_preview)
        for control in (self.quantity,self.price,self.fees,self.cash_amount,self.cash_principal):control.textChanged.connect(self.update_preview)
        self.day.dateChanged.connect(self.update_preview);self.asset_changed()

    def populate_assets(self,selected=''):
        self.asset.blockSignals(True);self.asset.clear()
        for p in self.positions:
            if p['asset_class']==self.asset_class.currentData():self.asset.addItem(p['symbol'])
        self.asset.setCurrentIndex(-1);self.asset.setEditText(selected);self.asset.blockSignals(False)
        if hasattr(self,'preview'):self.asset_changed()

    def asset_changed(self,*_):
        fixed=self.asset_class.currentData()=='renda_fixa'
        self.operation.blockSignals(True)
        self.operation.setItemText(0,'Aplicação' if fixed else 'Compra');self.operation.setItemText(1,'Resgate' if fixed else 'Venda')
        if fixed and self.operation.findData('balance')<0:self.operation.addItem('Atualizar saldo','balance')
        if not fixed and self.operation.findData('balance')>=0:self.operation.removeItem(self.operation.findData('balance'))
        self.operation.blockSignals(False)
        symbol=self.asset.currentText().strip().upper()
        self.position=next((p for p in self.positions if p['symbol']==symbol),None)
        if self.position:
            p=self.position
            if fixed:self.initial_note.setText('Saldo atual: '+(brl(p['balance_cents']) if p['balance_cents'] is not None else 'Não informado')+' · custo/principal: '+(brl(p['principal_cents']) if p['principal_cents'] is not None else 'Não informado')+'. Novas aplicações serão somadas a essa posição.')
            else:self.initial_note.setText('Posição atual: '+quantity(p['quantity_units'])+' · preço médio '+('R$ ••••' if active() else 'R$ '+units_number(p['average_units'],2))+'. Uma compra será somada a essa posição.')
        else:self.initial_note.setText('Novo código: a primeira compra criará o ativo com esse código e a classe selecionada.')
        self.update_preview()

    def fields(self):
        if self.asset_class.currentData()=='renda_fixa':
            op=self.operation.currentData()
            return dict(operation=op,traded_on=date_text(self.day),amount_cents=cents(self.cash_amount.text()),principal_cents=cents(self.cash_principal.text()) if op=='sell' else 0,fees_cents=cents(self.fees.text() or '0') if op!='balance' else 0,notes=self.notes.toPlainText())
        return dict(operation=self.operation.currentData(),traded_on=date_text(self.day),quantity_units=units(self.quantity.text()),price_units=units(self.price.text()),fees_cents=cents(self.fees.text() or '0'),notes=self.notes.toPlainText())

    def new_position(self):
        symbol=self.asset.currentText().strip().upper()
        values=dict(symbol=symbol,name=symbol,asset_class=self.asset_class.currentData(),quantity_units=0,average_units=0)
        if values['asset_class']=='renda_fixa':values.update(balance_cents=0,principal_cents=0)
        return values

    def update_preview(self,*_):
        fixed=self.asset_class.currentData()=='renda_fixa';op=self.operation.currentData()
        for control in (self.quantity,self.price):self.form.setRowVisible(control,not fixed)
        self.form.setRowVisible(self.cash_amount,fixed);self.form.setRowVisible(self.cash_principal,fixed and op=='sell');self.form.setRowVisible(self.fees,not fixed or op!='balance')
        self.form.labelForField(self.cash_amount).setText('Valor aplicado (R$)' if op=='buy' else 'Resgate bruto (R$)' if op=='sell' else 'Saldo no extrato (R$)')
        try:
            if fixed:
                fields=self.fields();total=fields['amount_cents']+(fields['fees_cents'] if op=='buy' else -fields['fees_cents'] if op=='sell' else 0)
                self.total.setText(brl(total)+(' · saldo observado' if op=='balance' else ' · inclui custos' if op=='buy' else ' · líquido informado'))
                p=self.position or self.new_position()
                if p['asset_class']!='renda_fixa':raise ValueError('Selecione a classe em que o ativo está cadastrado.')
                ident=int(self.trade['id'][3:]) if self.trade else None
                state=self.fixed_service.preview(p,fields,ident)
                self.preview.setText('Após recalcular o histórico: saldo '+brl(state['balance_cents'])+' · custo/principal '+brl(state['principal_cents']))
                return
            fields=self.fields();gross=valuation(fields['quantity_units'],fields['price_units'])
            total=gross+fields['fees_cents'] if fields['operation']=='buy' else gross-fields['fees_cents']
            self.total.setText(brl(total)+(' · inclui custos' if fields['operation']=='buy' else ' · líquido dos custos informados'))
            p=self.position or {**self.new_position(),'opening_quantity_units':None,'opening_average_units':None}
            if p['asset_class']!=self.asset_class.currentData():raise ValueError('O código já está cadastrado em outra classe. Selecione a classe correta.')
            state=self.service.preview(p,fields,ident=self.trade['id'] if self.trade else None)
            self.preview.setText('Após recalcular o histórico: '+quantity(state['quantity_units'])+' unidade(s) · preço médio '+('R$ ••••' if active() else 'R$ '+units_number(state['average_units'],2)))
        except ValueError as exc:
            self.preview.setText(str(exc))
            try:self.fields()
            except ValueError:self.total.setText('Preencha quantidade, preço e custos válidos.')

    def save(self):
        if self.position and self.position['asset_class']!=self.asset_class.currentData():raise ValueError('Selecione a classe em que o ativo está cadastrado.')
        fixed=self.asset_class.currentData()=='renda_fixa';service=self.fixed_service if fixed else self.service
        ident=(int(self.trade['id'][3:]) if fixed else self.trade['id']) if self.trade else None
        service.save(self.position['id'] if self.position else None,self.fields(),expected_revision=self.position['revision'] if self.position else None,
                          request_key=self.request_key,ident=ident,trade_revision=self.trade['revision'] if self.trade else None,
                          new_position=self.new_position() if self.position is None else None)


class OpeningPositionDialog(FormDialog):
    def __init__(self,service,position,parent=None):
        from horizonte.ui.investments import UnitEdit
        super().__init__('Ajustar posição inicial · '+position['symbol'],parent)
        self.service,self.position=service,position
        if position['asset_class']=='renda_fixa':
            from horizonte.services.fixed_income import FixedIncomeService
            self.service=FixedIncomeService(service.db)
            self.balance=MoneyEdit(number(position['opening_balance_cents']));self.principal=MoneyEdit(number(position['opening_principal_cents']))
            self.form.addRow('Saldo inicial (R$)',self.balance);self.form.addRow('Custo/principal inicial (R$)',self.principal)
            note=label('Informe a posição anterior às operações cadastradas. Todo o histórico será recalculado; resgates sem saldo serão recusados.','hint');note.setWordWrap(True);self.form.addRow(note)
            return
        self.quantity=UnitEdit(units_number(position['opening_quantity_units']))
        self.average=UnitEdit(units_number(position['opening_average_units']))
        self.form.addRow('Quantidade inicial',self.quantity);self.form.addRow('Preço médio inicial (R$)',self.average)
        note=label('Informe a posição que você já tinha antes dos lançamentos cadastrados. Compras e vendas serão reaplicadas na ordem das datas. Se uma venda ficar sem saldo, o ajuste será recusado.','hint');note.setWordWrap(True);self.form.addRow(note)

    def save(self):
        if self.position['asset_class']=='renda_fixa':
            self.service.change_opening(self.position['id'],cents(self.balance.text()),cents(self.principal.text()),expected_revision=self.position['revision']);return
        self.service.change_opening(self.position['id'],units(self.quantity.text()),units(self.average.text()),expected_revision=self.position['revision'])
