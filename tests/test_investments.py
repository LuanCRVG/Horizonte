import json,sqlite3
from contextlib import closing
from decimal import Decimal
import pytest
from horizonte.db import Database,APP_ID,MIGRATIONS,SCHEMA_VERSION
from horizonte.investments import SCALE,CLASSES,units,decimal_units,valuation,split_cents,toward_targets,purchase_estimate
from horizonte.services.investments import InvestmentService,read_import
from horizonte.services.backup import BackupService,validate_backup
from horizonte.services.reset import ResetService
from horizonte.services.investment_quotes import fetch_quotes,SOURCE,MAX_RESPONSE


def targets(**values):return {k:values.get(k,0) for k in CLASSES}
def position(symbol='ALFA3',asset_class='acoes',quantity='1',average='10',price='10',**extras):
    return dict(symbol=symbol,name=symbol,asset_class=asset_class,quantity_units=decimal_units(quantity),average_units=decimal_units(average),price_units=decimal_units(price) if price is not None else None,**extras)


def test_high_precision_cost_and_decimal_boundaries():
    assert valuation(units('6'),units('8,5083'))==5105
    assert units('1.234,00000001')==123400000001
    assert decimal_units(Decimal('8.5083'))==850830000
    for value in ('NaN','Infinity','-1','1e9999999','0.123456789'):
        with pytest.raises(ValueError):decimal_units(value)
    for value in ('-1','1.50','1,123456789','1'*200):
        with pytest.raises(ValueError):units(value)


@pytest.mark.parametrize('amount',[0,1,2,3,99,100,288700,999999999999])
def test_cent_split_is_exact_and_ties_stable(amount):
    parts=split_cents(amount,[1,1,1]);assert sum(parts)==amount and max(parts)-min(parts)<=1
    assert parts==sorted(parts,reverse=True)


def test_distribution_for_empty_portfolio_and_overweight_class(db):
    s=InvestmentService(db);s.save_strategy(targets(acoes=2500,fiis=1500,renda_fixa=6000))
    empty=s.simulate(10000)
    assert [r['amount'] for r in empty['classes'][:3]]==[2500,1500,6000]
    assert sum(r['amount'] for r in empty['assets'])==10000
    s.save(position(quantity='10',price='30'))
    s.save(position('BETA11','fiis',quantity='10',price='10'))
    s.save(position('CDB-TESTE','renda_fixa',quantity='0',price=None,balance_cents=60000,principal_cents=60000))
    result=s.simulate(10000)
    assert [r['amount'] for r in result['classes'][:3]]==[0,5200,4800]
    assert result['after']==110000
    assert sum(r['amount'] for r in result['assets'])==10000
    assert sum(r['used']+r['residual'] for r in result['assets'])==10000
    fii=next(r for r in result['assets'] if r['symbol']=='BETA11')
    assert fii['quantity']==5*SCALE and fii['used']==5000 and fii['residual']==200


def test_missing_quote_never_uses_average_as_market_value(db):
    s=InvestmentService(db);s.save_strategy(targets(acoes=10000));s.save(position(price=None))
    p=s.portfolio();assert not p['complete'] and p['total']==0 and p['cost']==1000
    with pytest.raises(ValueError,match='ALFA3'):s.simulate(100)


def test_simulation_and_preferences_do_not_move_cash_or_savings(finance,entry):
    f=finance[0];entry();s=InvestmentService(f.db)
    before={table:[tuple(r) for r in f.db.conn.execute('SELECT * FROM '+table)] for table in ('entries','accounts','transfers','savings_records','budgets')}
    s.save_strategy(targets(fiis=10000));ident=s.save(position('BETA11','fiis',price='20'))
    result=s.simulate(1500);assert result['assets'][0]['quantity']==0 and result['assets'][0]['residual']==1500
    row=s.get(ident);s.save({**row,'quantity_units':units('2')},ident=ident,expected_revision=row['revision'])
    assert before=={table:[tuple(r) for r in f.db.conn.execute('SELECT * FROM '+table)] for table in before}
    assert not f.db.get_setting('surplus_reserve_bps')


def test_asset_weights_and_excluded_positions(db):
    s=InvestmentService(db);s.save_strategy(targets(acoes=10000))
    s.save(position('ALFA3',quantity='0',weight=1));s.save(position('BETA4',quantity='0',weight=3))
    s.save(position('GAMA3',quantity='0',in_plan=False))
    result=s.simulate(10000)
    assert {r['symbol']:r['amount'] for r in result['assets']}=={'ALFA3':2500,'BETA4':7500}


def test_percent_validation_revision_and_quote_conflict(db):
    s=InvestmentService(db)
    for bad in (targets(acoes=9999),targets(acoes=10001),targets(acoes=True)):
        with pytest.raises(ValueError):s.save_strategy(bad)
    ident=s.save(position());old=s.get(ident)
    s.save({**old,'quantity_units':units('3')},ident=ident,expected_revision=old['revision'])
    with pytest.raises(ValueError):s.save(old,ident=ident,expected_revision=old['revision'])
    changed,skipped=s.apply_quotes([dict(symbol='ALFA3',price_units=units('99'),price_source=SOURCE)],{ident:0})
    assert not changed and skipped==['ALFA3'] and s.get(ident)['price_units']==units('10')


def test_import_is_reviewable_nonduplicating_and_atomic(db):
    data={'format':'horizonte.investments.v1','source':'Teste','positions':[{'symbol':'BETA11','name':'Teste','asset_class':'fiis','quantity':'3','average_price':'8.5083'},{'symbol':'CDB-TESTE','name':'CDB','asset_class':'renda_fixa','balance':'10.00','selected':False}]}
    preview=read_import(json.dumps(data).encode());assert preview['rows'][1]['selected'] is False
    s=InvestmentService(db);record=preview['rows'][0]['values']
    assert s.import_positions([record],source='Teste')==(1,0,0)
    assert s.import_positions([record],source='Teste')==(0,0,1)
    assert s.get(s.all()[0]['id'])['quantity_units']==3*SCALE
    with pytest.raises(ValueError):s.import_positions([record,record])
    data['source_url']='file:///C:/Windows/cmd.exe'
    with pytest.raises(ValueError):read_import(json.dumps(data).encode())


def test_v8_migration_backup_reset_and_restore_preserve_investments(tmp_path):
    path=tmp_path/'old.sqlite3'
    with closing(sqlite3.connect(path)) as con:
        con.executescript(''.join(MIGRATIONS[v] for v in range(1,9))+f'PRAGMA application_id={APP_ID};PRAGMA user_version=8;')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Preservar','Dinheiro',12345,'2024-01-01')");con.commit()
    db=Database(path)
    try:
        assert db.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        old=list((tmp_path/'backups').glob('*pre-migracao*'))[0];assert validate_backup(old)['version']==8
        assert db.conn.execute('SELECT opening_cents FROM accounts').fetchone()[0]==12345
        s=InvestmentService(db);s.save_strategy(targets(acoes=10000));s.save(position())
        backup=BackupService(db);saved=backup.create();assert validate_backup(saved)['version']==SCHEMA_VERSION
        safety=ResetService(db,backup).reset();assert not s.all()
        with closing(sqlite3.connect(safety)) as con:assert con.execute('SELECT count(*) FROM investment_positions').fetchone()[0]==1
        backup.restore(saved)
        assert len(InvestmentService(db).all())==1
    finally:db.close()


class Response:
    def __init__(self,data):self.data=data if isinstance(data,bytes) else json.dumps(data).encode()
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def read(self,n):return self.data[:n]
class Opener:
    def __init__(self,pages):self.pages=iter(pages);self.urls=[]
    def open(self,request,timeout):self.urls.append(request.full_url);assert timeout==10;return Response(next(self.pages))


def test_quotes_exact_symbol_currency_zero_and_pagination():
    opener=Opener([{'stocks':[{'stock':'ALFA4','close':1},{'stock':'ALFA3','close':0},{'stock':'BETA11','close':9.75}],'totalPages':2},{'stocks':[{'stock':'ALFA3','close':12.3456}],'totalPages':2}])
    result=fetch_quotes(['ALFA3','BETA11'],opener=opener)
    assert not result['missing'] and len(result['quotes'])==2
    assert next(q for q in result['quotes'] if q['symbol']=='ALFA3')['price_units']==units('12,3456')
    assert all(q['price_as_of'] is None and q['price_source']==SOURCE for q in result['quotes'])
    assert all('ALFA3' not in u and 'BETA11' not in u for u in opener.urls)
    result=fetch_quotes(['ALFA3'],opener=Opener([{'stocks':[{'stock':'ALFA3','close':10,'currency':'USD'}]}]))
    assert result['missing']==['ALFA3']


@pytest.mark.parametrize('response',[{'error':True},b'{bad',b'x'*(MAX_RESPONSE+1)],ids=['formato_invalido','json_invalido','resposta_grande'])
def test_bad_quote_payload_preserves_existing_price(db,response):
    s=InvestmentService(db);ident=s.save(position())
    with pytest.raises(ValueError):fetch_quotes(['ALFA3'],opener=Opener([response]))
    assert s.get(ident)['price_units']==units('10')
