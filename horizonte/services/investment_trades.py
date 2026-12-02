"""Histórico local da carteira, independente das contas e baixas financeiras."""
from datetime import date,datetime,timezone
import uuid
from horizonte.investment_trades import replay,valid_trade
from horizonte.services.investments import InvestmentService,valid_position


class InvestmentTradeService:
    def __init__(self,db):self.db=db;self.positions=InvestmentService(db)

    def all(self,position_id=None):
        return [dict(r) for r in self.db.conn.execute('''SELECT t.*,p.symbol,p.asset_class FROM investment_trades t
            JOIN investment_positions p ON p.id=t.position_id WHERE t.voided_at IS NULL
            AND (? IS NULL OR t.position_id=?) ORDER BY t.traded_on,t.id''',(position_id,position_id))]

    def get(self,ident):
        if isinstance(ident,str) and ident.startswith('rf:'):
            from horizonte.services.fixed_income import FixedIncomeService
            return {**FixedIncomeService(self.db).get(int(ident[3:])),'id':ident,'quantity_units':None,'price_units':None,'asset_class':'renda_fixa'}
        row=self.db.conn.execute('SELECT * FROM investment_trades WHERE id=? AND voided_at IS NULL',(ident,)).fetchone()
        if row is None:raise ValueError('Lançamento não encontrado. Atualize a lista.')
        return dict(row)

    def state(self,position,records=None):
        opening=position.get('opening_quantity_units')
        return replay(position['quantity_units'] if opening is None else opening,
                      position['average_units'] if opening is None else position['opening_average_units'],
                      self.all(position['id']) if records is None else records,position['asset_class'])

    def preview(self,position,values,*,ident=None):
        fields=valid_trade(values);records=self.all(position['id']) if position.get('id') else []
        records=[r for r in records if r['id']!=ident]
        records.append({**fields,'id':ident if ident is not None else max((r['id'] for r in records),default=0)+1})
        return self.state(position,records)

    def save(self,position_id,values,*,expected_revision,request_key=None,ident=None,trade_revision=None,new_position=None):
        fields=valid_trade(values)
        if fields['traded_on']>date.today().isoformat():raise ValueError('Registre apenas operações já realizadas; a data não pode ser futura.')
        with self.db.transaction() as con:
            if ident is None:
                request_key=request_key or uuid.uuid4().hex
                if not isinstance(request_key,str) or not 1<=len(request_key)<=100:raise ValueError('Identificador da operação inválido.')
                old=con.execute('SELECT * FROM investment_trades WHERE request_key=?',(request_key,)).fetchone()
                if old:
                    if old['voided_at'] is not None or any(old[k]!=v for k,v in fields.items()) or (position_id is not None and old['position_id']!=position_id):
                        raise ValueError('Este identificador já foi usado por outra operação.')
                    if position_id is None and (not new_position or self.positions.get(old['position_id'])['symbol']!=new_position.get('symbol','').strip().upper()):
                        raise ValueError('Este identificador já foi usado por outro ativo.')
                    return old['id']
            if position_id is None:
                if fields['operation']!='buy' or not new_position:raise ValueError('Escolha um ativo existente para vender.')
                metadata=valid_position(new_position)
                if metadata['quantity_units'] or metadata['average_units'] or metadata['asset_class']=='renda_fixa':raise ValueError('Crie o novo ativo com posição inicial zero e registre a compra.')
                position_id=self.positions.save(metadata);expected_revision=0
            position=self.positions.get(position_id)
            if position['revision']!=expected_revision:raise ValueError('A posição mudou. Reabra o lançamento antes de salvar.')
            if position['asset_class']=='renda_fixa':raise ValueError('Renda fixa usa saldo e valor aplicado informados. Compras/vendas são para ativos com quantidade e preço.')
            if position['opening_quantity_units'] is None:
                con.execute('UPDATE investment_positions SET opening_quantity_units=quantity_units,opening_average_units=average_units WHERE id=?',(position_id,))
                position=self.positions.get(position_id)
            if ident is None:
                keys=['position_id',*fields,'request_key']
                ident=con.execute('INSERT INTO investment_trades('+','.join(keys)+') VALUES ('+','.join('?' for _ in keys)+')',
                                  (position_id,*fields.values(),request_key)).lastrowid
                action='created'
            else:
                old=self.get(ident)
                if old['position_id']!=position_id or old['revision']!=trade_revision:raise ValueError('O lançamento mudou. Reabra antes de salvar.')
                con.execute('UPDATE investment_trades SET '+','.join(k+'=?' for k in fields)+',revision=revision+1 WHERE id=?',(*fields.values(),ident));action='edited'
            self._apply(position)
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment_trade',?,?)",(ident,action))
            return ident

    def _apply(self,position):
        state=self.state(position)
        valid_position({**position,'quantity_units':state['quantity_units'],'average_units':state['average_units']})
        self.db.conn.execute('UPDATE investment_positions SET quantity_units=?,average_units=?,revision=revision+1 WHERE id=?',
                             (state['quantity_units'],state['average_units'],position['id']))
        self.positions.portfolio()
        return state

    def void(self,ident,*,trade_revision,expected_revision):
        if isinstance(ident,str) and ident.startswith('rf:'):
            from horizonte.services.fixed_income import FixedIncomeService
            return FixedIncomeService(self.db).void(int(ident[3:]),trade_revision=trade_revision,expected_revision=expected_revision)
        with self.db.transaction() as con:
            trade=self.get(ident);position=self.positions.get(trade['position_id'])
            if trade['revision']!=trade_revision or position['revision']!=expected_revision:raise ValueError('O histórico mudou. Atualize antes de excluir.')
            con.execute('UPDATE investment_trades SET voided_at=?,revision=revision+1 WHERE id=?',(datetime.now(timezone.utc).isoformat(),ident))
            self._apply(position)
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment_trade',?,'voided')",(ident,))

    def change_opening(self,position_id,quantity,average,*,expected_revision):
        with self.db.transaction() as con:
            position=self.positions.get(position_id)
            if position['revision']!=expected_revision or position['opening_quantity_units'] is None:raise ValueError('Atualize a posição antes de ajustar o saldo inicial.')
            valid_position({**position,'quantity_units':quantity,'average_units':average})
            con.execute('UPDATE investment_positions SET opening_quantity_units=?,opening_average_units=? WHERE id=?',(quantity,average,position_id))
            self._apply(self.positions.get(position_id))
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment',?,'opening_adjusted')",(position_id,))

    def summary(self,position_id=None):
        positions=[self.positions.get(position_id)] if position_id is not None else self.positions.all()
        records=[]
        for p in positions:
            if p['opening_quantity_units'] is not None:records.extend(self.state(p)['history'])
            if p['opening_balance_cents'] is not None:
                from horizonte.services.fixed_income import FixedIncomeService
                records.extend({**r,'id':'rf:'+str(r['id'])} for r in FixedIncomeService(self.db).state(p)['history'])
        records.sort(key=lambda r:(r['traded_on'],str(r['id'])))
        months={}
        for r in records:
            if r['operation']=='balance':continue
            month=r['traded_on'][:7];group=months.setdefault(month,dict(buy=0,sell=0))
            group[r['operation']]+=r['total_cents']
        return dict(records=records,months=months,buys=sum(r['total_cents'] for r in records if r['operation']=='buy'),
                    sales=sum(r['total_cents'] for r in records if r['operation']=='sell'),
                    realized=sum(r['realized_cents'] or 0 for r in records))


def validate_history(con):
    """Valida também bases restauradas, inclusive a posição derivada do histórico."""
    from horizonte.investments import MAX_UNITS
    def rows(sql):
        cursor=con.execute(sql);keys=[c[0] for c in cursor.description]
        return [dict(zip(keys,r)) for r in cursor]
    trades=rows('SELECT * FROM investment_trades')
    for r in trades:
        valid_trade(r)
        if type(r['revision']) is not int or r['revision']<0:raise ValueError('Revisão de operação inválida no backup.')
        if r['voided_at'] is not None:
            try:datetime.fromisoformat(r['voided_at'])
            except (ValueError,TypeError):raise ValueError('Data de exclusão inválida no histórico.') from None
    for p in rows('SELECT * FROM investment_positions'):
        records=[r for r in trades if r['position_id']==p['id']]
        opening=p['opening_quantity_units'];average=p['opening_average_units']
        if opening is None:
            if records or average is not None:raise ValueError('O histórico não contém a posição inicial.')
            continue
        if any(type(v) is not int or not 0<=v<=MAX_UNITS for v in (opening,average)) or p['asset_class']=='renda_fixa':
            raise ValueError('Posição inicial inválida no histórico.')
        state=replay(opening,average,[r for r in records if r['voided_at'] is None],p['asset_class'])
        if (state['quantity_units'],state['average_units'])!=(p['quantity_units'],p['average_units']):
            raise ValueError('A posição do investimento não corresponde ao histórico de operações.')
