from contextlib import closing
from datetime import date,timedelta
import sqlite3
import pytest
from horizonte.db import Database,MIGRATIONS,APP_ID,SCHEMA_VERSION
from horizonte.investments import units,SCALE
from horizonte.investment_trades import rounded
from horizonte.services.investments import InvestmentService
from horizonte.services.investment_trades import InvestmentTradeService
from horizonte.services.backup import BackupService,validate_backup
from horizonte.services.reset import ResetService


def position(db,quantity='2',average='10',category='acoes'):
    s=InvestmentService(db)
    return s.save(dict(symbol='ALFA3',name='Ativo fictício',asset_class=category,quantity_units=units(quantity),average_units=units(average),price_units=units('15')))


def fields(operation='buy',quantity='1',price='20',day='2024-01-15',fees=0):
    return dict(operation=operation,traded_on=day,quantity_units=units(quantity),price_units=units(price),fees_cents=fees)


def save(service,ident,**changes):
    return service.save(ident,fields(**changes),expected_revision=service.positions.get(ident)['revision'])


def test_purchase_adds_quantity_weighted_cost_and_fees_without_cash_changes(finance,entry):
    f=finance[0];entry();db=f.db;ident=position(db);s=InvestmentTradeService(db)
    tables=('entries','accounts','transfers','savings_records','budgets')
    before={t:[tuple(r) for r in db.conn.execute('SELECT * FROM '+t)] for t in tables}
    save(s,ident,quantity='2',price='20',fees=100)
    p=s.positions.get(ident);state=s.state(p)
    assert p['quantity_units']==units('4') and p['average_units']==units('15,25')
    assert p['opening_quantity_units']==units('2') and state['cost_cents']==6100
    assert s.summary()['buys']==4100 and s.summary()['realized']==0
    assert before=={t:[tuple(r) for r in db.conn.execute('SELECT * FROM '+t)] for t in tables}


def test_sale_preserves_average_and_full_sale_clears_cost(db):
    ident=position(db);s=InvestmentTradeService(db)
    save(s,ident,operation='sell',quantity='1',price='15',fees=100)
    p=s.positions.get(ident)
    assert p['quantity_units']==SCALE and p['average_units']==units('10')
    assert s.summary()['realized']==400 and s.summary()['sales']==1400
    save(s,ident,operation='sell',quantity='1',price='8',day='2024-02-01')
    assert s.positions.get(ident)['average_units']==0 and s.state(s.positions.get(ident))['cost_cents']==0
    assert s.summary()['realized']==200


def test_edit_and_void_replay_every_later_operation_atomically(db):
    ident=position(db,'0','0');s=InvestmentTradeService(db)
    first=save(s,ident,quantity='3',price='10',day='2024-01-01')
    second=save(s,ident,operation='sell',quantity='2',price='15',day='2024-01-05')
    p=s.positions.get(ident);t=s.get(first)
    with pytest.raises(ValueError,match='supera'):
        s.void(first,trade_revision=t['revision'],expected_revision=p['revision'])
    assert len(s.all())==2 and s.positions.get(ident)==p
    with pytest.raises(ValueError,match='supera'):
        s.save(ident,fields(quantity='1',price='10',day='2024-01-01'),ident=first,trade_revision=t['revision'],expected_revision=p['revision'])
    assert s.get(first)['quantity_units']==units('3')
    s.save(ident,fields(quantity='4',price='20',day='2024-01-01'),ident=first,trade_revision=t['revision'],expected_revision=p['revision'])
    assert s.positions.get(ident)['quantity_units']==units('2') and s.summary()['realized']==-1000
    t=s.get(second);p=s.positions.get(ident);s.void(second,trade_revision=t['revision'],expected_revision=p['revision'])
    assert s.positions.get(ident)['quantity_units']==units('4') and len(s.all())==1
    assert s.db.conn.execute('SELECT count(*) FROM investment_trades').fetchone()[0]==2


def test_backdated_purchase_recomputes_average_before_sale(db):
    ident=position(db,'0','0');s=InvestmentTradeService(db)
    save(s,ident,quantity='2',price='10',day='2024-01-03')
    save(s,ident,operation='sell',price='20',day='2024-01-05')
    save(s,ident,price='40',day='2024-01-01')
    assert s.positions.get(ident)['average_units']==units('20') and s.summary()['realized']==0


@pytest.mark.parametrize('changes',[dict(quantity='0'),dict(price='0'),dict(quantity='0,5'),dict(fees=-1),dict(operation='sell',quantity='3'),dict(operation='sell',fees=100000),dict(day='9999-12-31')])
def test_invalid_trade_leaves_no_partial_initial_or_operation(db,changes):
    ident=position(db);s=InvestmentTradeService(db);old=s.positions.get(ident)
    with pytest.raises(ValueError):save(s,ident,**changes)
    assert s.positions.get(ident)==old and not s.all()


def test_new_asset_creation_and_double_submit_are_atomic(db):
    s=InvestmentTradeService(db);metadata=dict(symbol='NOVA11',name='NOVA11',asset_class='fiis')
    ident=s.save(None,fields(price='9,75'),expected_revision=None,request_key='one',new_position=metadata)
    assert s.save(None,fields(price='9,75'),expected_revision=None,request_key='one',new_position=metadata)==ident
    assert len(s.positions.all())==len(s.all())==1
    with pytest.raises(ValueError):s.save(None,fields(quantity='0,5'),expected_revision=None,new_position=dict(symbol='ERRO3',name='Erro',asset_class='acoes'))
    assert len(s.positions.all())==1


def test_unknown_initial_cost_and_fixed_income_are_explicitly_rejected(db):
    ident=position(db,average='0');s=InvestmentTradeService(db)
    with pytest.raises(ValueError,match='preço médio'):save(s,ident)
    fixed=s.positions.save(dict(symbol='CDB-TESTE',name='CDB teste',asset_class='renda_fixa',balance_cents=10000))
    with pytest.raises(ValueError,match='Renda fixa'):save(s,fixed)


def test_trade_revisions_and_managed_positions_protect_history(db):
    ident=position(db);s=InvestmentTradeService(db);old=s.positions.get(ident)
    trade=save(s,ident);current=s.positions.get(ident)
    with pytest.raises(ValueError,match='posição mudou'):s.save(ident,fields(),expected_revision=old['revision'])
    with pytest.raises(ValueError):s.positions.save({**current,'quantity_units':SCALE},ident=ident,expected_revision=current['revision'])
    with pytest.raises(ValueError,match='histórico'):s.positions.remove(ident,current['revision'])
    with pytest.raises(ValueError):s.void(trade,trade_revision=999,expected_revision=current['revision'])
    assert len(s.all())==1


def test_opening_adjustment_and_fractional_cost_reconcile(db):
    ident=position(db);s=InvestmentTradeService(db);save(s,ident,price='11,11',fees=1)
    p=s.positions.get(ident);s.change_opening(ident,units('1'),units('9,99'),expected_revision=p['revision'])
    p=s.positions.get(ident);assert p['quantity_units']==units('2') and p['average_units']==units('10,555')
    assert s.positions.portfolio()['cost']==2111
    save(s,ident,operation='sell',price='10',fees=0)
    assert s.summary()['realized']==-56
    from fractions import Fraction
    assert rounded(Fraction(-111,2))==-56 and rounded(Fraction(111,2))==56


def test_backup_restore_reset_and_tampered_history(db,tmp_path):
    ident=position(db);s=InvestmentTradeService(db);save(s,ident)
    backup=BackupService(db);saved=backup.create();assert validate_backup(saved)['version']==SCHEMA_VERSION
    ResetService(db,backup).reset();assert not s.all() and not s.positions.all()
    backup.restore(saved);assert len(s.all())==1 and s.positions.get(ident)['quantity_units']==units('3')
    bad=tmp_path/'bad.sqlite3';bad.write_bytes(saved.read_bytes())
    with closing(sqlite3.connect(bad)) as con:
        con.execute('UPDATE investment_positions SET quantity_units=1');con.commit()
    with pytest.raises(ValueError,match='histórico'):validate_backup(bad)


def test_v9_migration_preserves_existing_positions_and_cash(tmp_path):
    path=tmp_path/'v9.sqlite3'
    with closing(sqlite3.connect(path)) as con:
        con.executescript(''.join(MIGRATIONS[i] for i in range(1,10))+f'PRAGMA application_id={APP_ID};PRAGMA user_version=9;')
        con.execute("INSERT INTO investment_positions(symbol,name,asset_class,quantity_units,average_units) VALUES ('ALFA3','Teste','acoes',?,?)",(units('3'),units('9,1234')))
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Fictícia','Corrente',12345,'2024-01-01')");con.commit()
        old=tuple(con.execute('SELECT * FROM investment_positions').fetchone())
    db=Database(path)
    try:
        row=db.conn.execute('SELECT * FROM investment_positions').fetchone()
        assert tuple(row)[:len(old)]==old and row['opening_quantity_units'] is None
        assert db.conn.execute('SELECT opening_cents FROM accounts').fetchone()[0]==12345
        assert not db.conn.execute('SELECT * FROM investment_trades').fetchall()
        assert list((tmp_path/'backups').glob('*pre-migracao*'))
    finally:db.close()
