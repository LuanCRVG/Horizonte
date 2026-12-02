"""Aplicações, resgates e saldos confirmados no extrato, sem estimar rendimento."""
from datetime import date,datetime,timezone
import uuid
from horizonte.money import MAX_CENTS
from horizonte.services.investments import InvestmentService,valid_position


def valid_cashflow(values):
    op=values.get('operation');day=values.get('traded_on')
    if op not in ('buy','sell','balance'):raise ValueError('Escolha Aplicação, Resgate ou Atualizar saldo.')
    try:
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:raise ValueError()
    except (ValueError,TypeError):raise ValueError('Informe uma data válida.') from None
    result=dict(operation=op,traded_on=day)
    for key in ('amount_cents','principal_cents','fees_cents'):
        value=values.get(key,0)
        if type(value) is not int or not 0<=value<=MAX_CENTS:raise ValueError('Confira os valores em reais da operação.')
        result[key]=value
    if op!='balance' and not result['amount_cents']:raise ValueError('O valor da aplicação/resgate deve ser positivo.')
    if op=='balance' and (result['principal_cents'] or result['fees_cents']):raise ValueError('Atualizar saldo altera apenas o valor de referência; deixe principal/custos zerados.')
    if op=='buy' and result['principal_cents']:raise ValueError('Na aplicação, o custo é o valor aplicado mais os custos informados.')
    if op=='sell' and result['fees_cents']>result['amount_cents']:raise ValueError('Custos/impostos não podem superar o valor bruto do resgate.')
    notes=values.get('notes','')
    if not isinstance(notes,str) or len(notes)>2000:raise ValueError('Use até 2.000 caracteres nas observações.')
    result['notes']=notes.strip();return result


def replay_cash(balance,principal,records):
    if balance is None or principal is None:raise ValueError('Informe saldo e valor aplicado da posição inicial antes de registrar operações.')
    history=[]
    for record in sorted(records,key=lambda r:(r['traded_on'],r['id'])):
        r=valid_cashflow(record);amount=r['amount_cents'];fees=r['fees_cents'];realized=None
        if r['operation']=='buy':balance+=amount;principal+=amount+fees;total=amount+fees
        elif r['operation']=='sell':
            if amount>balance or r['principal_cents']>principal:raise ValueError('O resgate supera o saldo ou custo/principal disponível nessa data. Atualize o saldo pelo extrato antes de resgatar.')
            balance-=amount;principal-=r['principal_cents'];total=amount-fees;realized=total-r['principal_cents']
            if not balance and principal:raise ValueError('No resgate total, informe todo o custo/principal restante para encerrar a posição.')
        else:balance=amount;total=amount
        if balance>MAX_CENTS or principal>MAX_CENTS:raise ValueError('A posição ultrapassa o limite monetário.')
        history.append({**record,'gross_cents':amount,'total_cents':total,'realized_cents':realized,'balance_after':balance,'cost_after':principal,
                        'quantity_units':None,'price_units':None,'asset_class':'renda_fixa'})
    return dict(balance_cents=balance,principal_cents=principal,history=history)


class FixedIncomeService:
    def __init__(self,db):self.db=db;self.positions=InvestmentService(db)

    def all(self,position_id=None):
        return [dict(r) for r in self.db.conn.execute('''SELECT t.*,p.symbol FROM investment_cashflows t JOIN investment_positions p ON p.id=t.position_id
            WHERE voided_at IS NULL AND (? IS NULL OR position_id=?) ORDER BY traded_on,t.id''',(position_id,position_id))]

    def get(self,ident):
        r=self.db.conn.execute('SELECT * FROM investment_cashflows WHERE id=? AND voided_at IS NULL',(ident,)).fetchone()
        if r is None:raise ValueError('Operação de renda fixa não encontrada.')
        return dict(r)

    def state(self,p,records=None):
        managed=p.get('opening_balance_cents') is not None
        return replay_cash(p['opening_balance_cents'] if managed else p.get('balance_cents'),p['opening_principal_cents'] if managed else p.get('principal_cents'),
                           self.all(p['id']) if records is None else records)

    def preview(self,p,values,ident=None):
        fields=valid_cashflow(values);records=self.all(p['id']) if p.get('id') else []
        records=[r for r in records if r['id']!=ident]
        return self.state(p,[*records,{**fields,'id':ident if ident is not None else max((r['id'] for r in records),default=0)+1}])

    def _apply(self,p):
        state=self.state(p)
        valid_position({**p,'balance_cents':state['balance_cents'],'principal_cents':state['principal_cents']})
        self.db.conn.execute('UPDATE investment_positions SET balance_cents=?,principal_cents=?,revision=revision+1 WHERE id=?',(state['balance_cents'],state['principal_cents'],p['id']))
        self.positions.portfolio();return state

    def save(self,position_id,values,*,expected_revision,request_key=None,ident=None,trade_revision=None,new_position=None):
        fields=valid_cashflow(values)
        if fields['traded_on']>date.today().isoformat():raise ValueError('Registre apenas operações já realizadas.')
        with self.db.transaction() as con:
            request_key=request_key or uuid.uuid4().hex
            if not isinstance(request_key,str) or not 1<=len(request_key)<=100:raise ValueError('Identificador da operação inválido.')
            if ident is None:
                previous=con.execute('SELECT * FROM investment_cashflows WHERE request_key=?',(request_key,)).fetchone()
                if previous:
                    target=position_id==previous['position_id'] if position_id is not None else bool(new_position and self.positions.get(previous['position_id'])['symbol']==str(new_position.get('symbol','')).strip().upper())
                    if not target or previous['voided_at'] is not None or any(previous[k]!=v for k,v in fields.items()):raise ValueError('Este identificador já foi usado em outra operação.')
                    return previous['id']
            if position_id is None:
                if fields['operation']!='buy' or not new_position:raise ValueError('Escolha uma posição existente para resgatar/atualizar saldo.')
                metadata=valid_position(new_position)
                if metadata['asset_class']!='renda_fixa' or metadata['balance_cents']!=0 or metadata['principal_cents']!=0:raise ValueError('Uma nova aplicação deve começar com saldo e custo zero.')
                position_id=self.positions.save(metadata);expected_revision=0
            p=self.positions.get(position_id)
            if p['asset_class']!='renda_fixa' or p['revision']!=expected_revision:raise ValueError('A posição mudou. Reabra a operação de renda fixa.')
            if p['opening_balance_cents'] is None:
                self.state(p,[])
                con.execute('UPDATE investment_positions SET opening_balance_cents=balance_cents,opening_principal_cents=principal_cents WHERE id=?',(position_id,));p=self.positions.get(position_id)
            if ident is None:
                keys=['position_id',*fields,'request_key']
                ident=con.execute('INSERT INTO investment_cashflows('+','.join(keys)+') VALUES ('+','.join('?' for _ in keys)+')',(position_id,*fields.values(),request_key)).lastrowid;action='created'
            else:
                old=self.get(ident)
                if old['position_id']!=position_id or old['revision']!=trade_revision:raise ValueError('O lançamento mudou. Reabra antes de salvar.')
                con.execute('UPDATE investment_cashflows SET '+','.join(k+'=?' for k in fields)+',revision=revision+1 WHERE id=?',(*fields.values(),ident));action='edited'
            self._apply(p)
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('fixed_income',?,?)",(ident,action));return ident

    def void(self,ident,*,trade_revision,expected_revision):
        with self.db.transaction() as con:
            r=self.get(ident);p=self.positions.get(r['position_id'])
            if r['revision']!=trade_revision or p['revision']!=expected_revision:raise ValueError('A posição mudou. Atualize antes de excluir.')
            con.execute('UPDATE investment_cashflows SET voided_at=?,revision=revision+1 WHERE id=?',(datetime.now(timezone.utc).isoformat(),ident));self._apply(p)
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('fixed_income',?,'voided')",(ident,))

    def change_opening(self,ident,balance,principal,*,expected_revision):
        with self.db.transaction() as con:
            p=self.positions.get(ident)
            if p['revision']!=expected_revision or p['opening_balance_cents'] is None:raise ValueError('Atualize a posição antes de ajustar o saldo inicial.')
            valid_position({**p,'balance_cents':balance,'principal_cents':principal})
            con.execute('UPDATE investment_positions SET opening_balance_cents=?,opening_principal_cents=? WHERE id=?',(balance,principal,ident));self._apply(self.positions.get(ident))
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment',?,'fixed_opening_adjusted')",(ident,))


def validate_fixed_income(con):
    def rows(sql):
        cursor=con.execute(sql);keys=[c[0] for c in cursor.description];return [dict(zip(keys,r)) for r in cursor]
    records=rows('SELECT * FROM investment_cashflows')
    for r in records:
        valid_cashflow(r)
        if type(r['revision']) is not int or r['revision']<0:raise ValueError('Revisão inválida no histórico de renda fixa.')
        if r['voided_at'] is not None:
            try:datetime.fromisoformat(r['voided_at'])
            except (ValueError,TypeError):raise ValueError('Data inválida no histórico de renda fixa.') from None
    for p in rows('SELECT * FROM investment_positions'):
        own=[r for r in records if r['position_id']==p['id']]
        if p['opening_balance_cents'] is None:
            if own or p['opening_principal_cents'] is not None:raise ValueError('Posição inicial de renda fixa incompleta.')
            continue
        if p['asset_class']!='renda_fixa' or any(type(p[k]) is not int or not 0<=p[k]<=MAX_CENTS for k in ('opening_balance_cents','opening_principal_cents')):raise ValueError('Posição inicial de renda fixa inválida.')
        state=replay_cash(p['opening_balance_cents'],p['opening_principal_cents'],[r for r in own if r['voided_at'] is None])
        if (state['balance_cents'],state['principal_cents'])!=(p['balance_cents'],p['principal_cents']):raise ValueError('A renda fixa não corresponde ao histórico de operações.')
