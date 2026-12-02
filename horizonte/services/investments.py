"""Carteira independente do caixa: salvar posição e simular nunca dá baixa/aporta."""
from datetime import date,datetime,timezone
from decimal import Decimal
import json,re
from horizonte.investments import CLASSES,SCALE,MAX_UNITS,decimal_units,valuation,toward_targets,purchase_estimate,split_cents
from horizonte.money import MAX_CENTS


def utcnow():return datetime.now(timezone.utc).isoformat(timespec='seconds')


def valid_position(value):
    fields=dict(value)
    symbol=str(fields.get('symbol','')).strip().upper()
    name=str(fields.get('name','')).strip()
    category=fields.get('asset_class')
    sector=str(fields.get('sector','')).strip();notes=str(fields.get('notes','')).strip()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._-]{1,31}',symbol):raise ValueError('Use um código com 2 a 32 letras/números, ponto, traço ou sublinhado.')
    if not 1<=len(name)<=120 or len(sector)>80 or len(notes)>2000 or not isinstance(category,str) or category not in CLASSES:
        raise ValueError('Confira nome, classe, setor e observações da posição.')
    result=dict(symbol=symbol,name=name,asset_class=category,sector=sector,notes=notes)
    for key in ('quantity_units','average_units'):
        item=fields.get(key,0)
        if type(item) is not int or not 0<=item<=MAX_UNITS:raise ValueError('Quantidade/preço médio inválido.')
        result[key]=item
    price=fields.get('price_units')
    if price is not None and (type(price) is not int or not 1<=price<=MAX_UNITS):raise ValueError('A cotação deve ser positiva.')
    result['price_units']=price
    for key in ('balance_cents','principal_cents'):
        item=fields.get(key)
        if item is not None and (type(item) is not int or not 0<=item<=MAX_CENTS):raise ValueError('Saldo/valor aplicado inválido.')
        if category!='renda_fixa' and item is not None:raise ValueError('Saldo direto só se aplica a renda fixa; nos demais ativos, use quantidade e preço.')
        result[key]=item
    for key in ('price_as_of','checked_at'):
        item=fields.get(key)
        if item is not None:
            try:
                if not isinstance(item,str) or len(item)>40:raise ValueError()
                datetime.fromisoformat(item.replace('Z','+00:00'))
            except (ValueError,TypeError):raise ValueError('Data de referência inválida.') from None
        result[key]=item
    result['price_source']=str(fields.get('price_source','')).strip()
    if len(result['price_source'])>160:raise ValueError('Fonte da cotação muito longa.')
    enabled=fields.get('in_plan',1);weight=fields.get('weight',1)
    if type(enabled) not in (int,bool) or enabled not in (0,1) or type(weight) is not int or not 1<=weight<=100:
        raise ValueError('Confira participação e peso do ativo na simulação.')
    result.update(in_plan=int(enabled),weight=weight)
    valuation(result['quantity_units'],result['average_units'])
    if price is not None:valuation(result['quantity_units'],price)
    return result


class InvestmentService:
    def __init__(self,db):self.db=db

    def all(self):
        return [dict(r) for r in self.db.conn.execute('SELECT * FROM investment_positions ORDER BY asset_class,symbol')]

    def get(self,ident):
        row=self.db.conn.execute('SELECT * FROM investment_positions WHERE id=?',(ident,)).fetchone()
        if row is None:raise ValueError('Posição não encontrada. Atualize a carteira.')
        return dict(row)

    def save(self,values,*,ident=None,expected_revision=None):
        fields=valid_position(values)
        with self.db.transaction() as con:
            if ident is None:
                if con.execute('SELECT 1 FROM investment_positions WHERE symbol=?',(fields['symbol'],)).fetchone():
                    raise ValueError('Este código já está na carteira/lista. Edite a posição existente.')
                keys=','.join(fields);marks=','.join('?' for _ in fields)
                ident=con.execute(f'INSERT INTO investment_positions({keys}) VALUES ({marks})',tuple(fields.values())).lastrowid
            else:
                old=self.get(ident)
                if old['revision']!=expected_revision:raise ValueError('A posição mudou. Reabra antes de salvar.')
                if old['opening_balance_cents'] is not None and any(fields[k]!=old[k] for k in ('asset_class','balance_cents','principal_cents')):
                    raise ValueError('Esta renda fixa é calculada pelo histórico. Use Aplicação, Resgate ou Atualizar saldo; para corrigir o saldo anterior, ajuste a posição inicial.')
                if old['opening_quantity_units'] is not None and any(fields[k]!=old[k] for k in ('asset_class','quantity_units','average_units')):
                    raise ValueError('Esta posição é calculada pelos lançamentos. Registre compras/vendas ou ajuste a posição inicial na aba Lançamentos.')
                con.execute('UPDATE investment_positions SET '+','.join(k+'=?' for k in fields)+',revision=revision+1 WHERE id=?',(*fields.values(),ident))
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment',?,'saved')",(ident,))
        return ident

    def remove(self,ident,revision):
        with self.db.transaction() as con:
            if self.get(ident)['revision']!=revision:raise ValueError('A posição mudou. Atualize antes de excluir.')
            if con.execute('SELECT 1 FROM investment_trades WHERE position_id=? UNION ALL SELECT 1 FROM investment_cashflows WHERE position_id=?',(ident,ident)).fetchone():
                raise ValueError('Este ativo tem histórico de operações. Preserve o cadastro; para corrigir compras ou vendas, use a aba Lançamentos.')
            con.execute('DELETE FROM investment_positions WHERE id=?',(ident,))
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment',?,'deleted')",(ident,))

    def strategy(self):
        value=self.db.get_setting('investments_targets')
        if not value:return None
        try:
            value=json.loads(value);self.validate_targets(value)
        except (ValueError,TypeError,json.JSONDecodeError):raise ValueError('Os percentuais salvos precisam ser revistos.') from None
        return value

    @staticmethod
    def validate_targets(targets):
        if (not isinstance(targets,dict) or set(targets)!=set(CLASSES)
                or any(type(v) is not int or not 0<=v<=10000 for v in targets.values())
                or sum(targets.values())!=10000):raise ValueError('Os percentuais por classe devem somar 100%, entre 0% e 100%.')

    def save_strategy(self,targets):
        self.validate_targets(targets)
        self.db.set_setting('investments_targets',json.dumps(targets,sort_keys=True))

    def portfolio(self):
        rows=self.all();classes={k:0 for k in CLASSES};missing=[];cost=0
        for row in rows:
            row['cost']=row['principal_cents'] if row['asset_class']=='renda_fixa' else valuation(row['quantity_units'],row['average_units'])
            if row['opening_quantity_units'] is not None:
                from horizonte.services.investment_trades import InvestmentTradeService
                row['cost']=InvestmentTradeService(self.db).state(row)['cost_cents']
            row['owned']=row['quantity_units']>0 if row['asset_class']!='renda_fixa' else bool(row['balance_cents'] or row['principal_cents'])
            if row['owned'] and row['asset_class']!='renda_fixa' and not row['average_units']:row['cost']=None
            if row['asset_class']=='renda_fixa':row['value']=row['balance_cents']
            else:row['value']=valuation(row['quantity_units'],row['price_units']) if row['price_units'] is not None else (None if row['owned'] else 0)
            if row['owned'] and row['value'] is None:missing.append(row['symbol'])
            classes[row['asset_class']]+=row['value'] or 0
            cost+=row['cost'] or 0
            row['result']=None if row['value'] is None or row['cost'] is None else row['value']-row['cost']
        if sum(classes.values())>MAX_CENTS or cost>MAX_CENTS:raise ValueError('A carteira ultrapassa o limite monetário do aplicativo.')
        percentages=split_cents(10000,list(classes.values())) if sum(classes.values()) else [0]*len(classes)
        return dict(rows=rows,classes=classes,percent_bps=dict(zip(classes,percentages)),total=sum(classes.values()),cost=cost,complete=not missing,missing=missing)

    def simulate(self,aporte):
        if type(aporte) is not int or not 0<=aporte<=MAX_CENTS:raise ValueError('Informe um aporte válido em reais.')
        targets=self.strategy()
        if targets is None:raise ValueError('Defina e salve os percentuais desejados antes de simular.')
        data=self.portfolio()
        if not data['complete']:raise ValueError('Atualize cotação/saldo das posições sem valor: '+', '.join(data['missing']))
        if data['total']+aporte>MAX_CENTS:raise ValueError('Aporte mais patrimônio ultrapassa o limite monetário.')
        keys=list(CLASSES);amounts=toward_targets([data['classes'][k] for k in keys],[targets[k] for k in keys],aporte)
        classes=[];assets=[]
        for key,amount in zip(keys,amounts):
            current=data['classes'][key]
            classes.append(dict(key=key,name=CLASSES[key],current=current,target_bps=targets[key],amount=amount,after=current+amount))
            selected=[r for r in data['rows'] if r['asset_class']==key and r['in_plan']]
            if not selected:
                if amount:assets.append(dict(symbol='Escolha um ativo',asset_class=key,amount=amount,quantity=None,used=None,residual=amount))
                continue
            distribution=toward_targets([r['value'] or 0 for r in selected],[r['weight'] for r in selected],amount)
            for row,part in zip(selected,distribution):
                if not part:continue
                assets.append(dict(symbol=row['symbol'],asset_class=key,amount=part,**purchase_estimate(part,row)))
        return dict(aporte=aporte,portfolio=data,classes=classes,assets=assets,after=data['total']+aporte)

    def apply_quotes(self,quotes,baseline):
        changed=0;skipped=[]
        with self.db.transaction() as con:
            for quote in quotes:
                row=con.execute('SELECT * FROM investment_positions WHERE symbol=?',(quote['symbol'],)).fetchone()
                if row is None or baseline.get(row['id'])!=row['revision']:
                    skipped.append(quote['symbol']);continue
                fields=valid_position({**dict(row),**quote})
                con.execute('''UPDATE investment_positions SET price_units=?,price_source=?,price_as_of=?,checked_at=?,revision=revision+1 WHERE id=?''',
                            (fields['price_units'],fields['price_source'],fields['price_as_of'],fields['checked_at'],row['id']))
                con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('investment',?,'quote_updated')",(row['id'],));changed+=1
        return changed,skipped

    def import_positions(self,records,*,update_existing=False,source=''):
        if not isinstance(records,list) or len(records)>100:raise ValueError('Importe até 100 posições por vez.')
        records=[valid_position(r) for r in records]
        if len({r['symbol'] for r in records})!=len(records):raise ValueError('Há códigos duplicados no arquivo.')
        added=updated=skipped=0
        with self.db.transaction() as con:
            for fields in records:
                old=con.execute('SELECT * FROM investment_positions WHERE symbol=?',(fields['symbol'],)).fetchone()
                if old and not update_existing:skipped+=1;continue
                self.save(fields,ident=old['id'] if old else None,expected_revision=old['revision'] if old else None)
                if old:updated+=1
                else:added+=1
            self.db.set_setting('investments_import_source',str(source)[:500])
            self.db.set_setting('investments_imported_at',utcnow())
        return added,updated,skipped


def read_import(content):
    if len(content)>131072:raise ValueError('O arquivo de carteira deve ter até 128 KB.')
    try:data=json.loads(content.decode('utf-8-sig'))
    except (UnicodeError,ValueError):raise ValueError('Selecione um arquivo JSON de carteira válido.') from None
    if not isinstance(data,dict) or data.get('format')!='horizonte.investments.v1' or not isinstance(data.get('positions'),list):
        raise ValueError('Formato de carteira desconhecido.')
    if len(data['positions'])>100:raise ValueError('Importe até 100 posições por vez.')
    rows=[]
    for entry in data['positions']:
        if not isinstance(entry,dict):raise ValueError('Posição inválida no arquivo.')
        fields={k:entry[k] for k in ('symbol','name','asset_class','sector','notes','weight','in_plan','price_source','price_as_of') if k in entry}
        for source,key in (('quantity','quantity_units'),('average_price','average_units'),('price','price_units')):
            fields[key]=decimal_units(entry[source]) if entry.get(source) is not None else (None if key=='price_units' else 0)
        for source,key in (('balance','balance_cents'),('principal','principal_cents')):
            if entry.get(source) is not None:
                scaled=decimal_units(entry[source]);fields[key]=(scaled*100+SCALE//2)//SCALE
        rows.append(dict(values=valid_position(fields),selected=entry.get('selected',True) is True))
    source_url=data.get('source_url','')
    if not isinstance(source_url,str) or (source_url and not re.fullmatch(r'https://chatgpt\.com/c/[0-9a-fA-F-]{36}',source_url)):
        raise ValueError('O link de origem do Radar é inválido.')
    return dict(source=str(data.get('source','Arquivo importado'))[:500],source_url=source_url,note=str(data.get('note',''))[:2000],rows=rows)
