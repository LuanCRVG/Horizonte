from datetime import date
import sqlite3
from contextlib import closing
import pytest
from horizonte.services.fixed_income import FixedIncomeService
from horizonte.services.investments import InvestmentService
from horizonte.services.investment_trades import InvestmentTradeService
from horizonte.services.portfolio_history import PortfolioHistory
from horizonte.services.backup import BackupService,validate_backup
from horizonte.services.reset import ResetService


def fixed(db,balance=30000,principal=30000):
    return InvestmentService(db).save(dict(symbol='CDB-TESTE',name='Título fictício',asset_class='renda_fixa',balance_cents=balance,principal_cents=principal))


def cash(operation='buy',amount=10000,principal=0,fees=0,day='2024-01-15'):
    return dict(operation=operation,amount_cents=amount,principal_cents=principal,fees_cents=fees,traded_on=day)


def save(s,ident,**kwargs):return s.save(ident,cash(**kwargs),expected_revision=s.positions.get(ident)['revision'])


def test_application_balance_and_partial_redemption_reconcile(finance):
    db=finance[0].db;ident=fixed(db);s=FixedIncomeService(db)
    before=[tuple(r) for r in db.conn.execute('SELECT * FROM accounts')]
    save(s,ident,fees=100)
    p=s.positions.get(ident);assert (p['balance_cents'],p['principal_cents'])==(40000,40100)
    save(s,ident,operation='balance',amount=45000,day='2024-01-20')
    save(s,ident,operation='sell',amount=15000,principal=12000,fees=500,day='2024-01-30')
    p=s.positions.get(ident);assert (p['balance_cents'],p['principal_cents'])==(30000,28100)
    result=InvestmentTradeService(db).summary();assert result['buys']==10100 and result['sales']==14500 and result['realized']==2500
    assert len(result['records'])==3 and all(r['quantity_units'] is None for r in result['records'])
    assert before==[tuple(r) for r in db.conn.execute('SELECT * FROM accounts')]
    assert s.positions.portfolio()['rows'][0]['result']==1900


@pytest.mark.parametrize('change',[dict(operation='sell',amount=40000,principal=30000),dict(operation='sell',amount=30000,principal=29000),dict(operation='sell',amount=100,principal=40000),dict(operation='buy',amount=0),dict(operation='buy',principal=1),dict(operation='balance',fees=1)])
def test_invalid_cashflow_rolls_back_initial_and_record(db,change):
    ident=fixed(db);s=FixedIncomeService(db);old=s.positions.get(ident)
    with pytest.raises(ValueError):save(s,ident,**change)
    assert not s.all() and s.positions.get(ident)==old


def test_initial_unknown_and_new_application_idempotency(db):
    ident=fixed(db,principal=None);s=FixedIncomeService(db)
    with pytest.raises(ValueError,match='posição inicial'):save(s,ident)
    metadata=dict(symbol='LCI-TESTE',name='LCI teste',asset_class='renda_fixa',balance_cents=0,principal_cents=0)
    first=s.save(None,cash(),expected_revision=None,request_key='same',new_position=metadata)
    assert s.save(None,cash(),expected_revision=None,request_key='same',new_position=metadata)==first
    assert len(s.all())==1


def test_edit_void_and_opening_adjustment_replay_later_rescue(db):
    ident=fixed(db);s=FixedIncomeService(db)
    first=save(s,ident,amount=10000);last=save(s,ident,operation='sell',amount=40000,principal=40000,day='2024-02-01')
    p=s.positions.get(ident);r=s.get(first)
    with pytest.raises(ValueError):s.void(first,trade_revision=r['revision'],expected_revision=p['revision'])
    assert len(s.all())==2
    with pytest.raises(ValueError):s.change_opening(ident,20000,20000,expected_revision=p['revision'])
    r=s.get(last);s.void(last,trade_revision=r['revision'],expected_revision=p['revision'])
    p=s.positions.get(ident);s.change_opening(ident,20000,20000,expected_revision=p['revision'])
    assert s.positions.get(ident)['balance_cents']==30000
    p=s.positions.get(ident)
    with pytest.raises(ValueError,match='histórico'):s.positions.save({**p,'balance_cents':123},ident=ident,expected_revision=p['revision'])
    with pytest.raises(ValueError,match='histórico'):s.positions.remove(ident,p['revision'])


def test_snapshot_uses_observations_and_preserves_unknown_cost(db):
    s=InvestmentService(db);ident=fixed(db,33000,30000);history=PortfolioHistory(db)
    history.capture(s.portfolio());row=history.months()[0]
    assert row['value']==33000 and row['cost']==30000 and row['gain']==3000
    assert row['day']==date.today().isoformat() and len(history.months())==1
    history.capture(s.portfolio());assert db.conn.execute('SELECT count(*) FROM investment_snapshots').fetchone()[0]==6
    assert history.months(asset_class='fiis')[0]['value']==0
    p=s.get(ident);s.save({**p,'principal_cents':None},ident=ident,expected_revision=p['revision']);history.capture(s.portfolio())
    assert history.months()[0]['cost'] is None and history.months()[0]['gain'] is None


def test_cashflows_and_snapshots_backup_reset_and_tamper(db,tmp_path):
    ident=fixed(db);s=FixedIncomeService(db);save(s,ident);PortfolioHistory(db).capture(s.positions.portfolio())
    b=BackupService(db);saved=b.create();validate_backup(saved)
    ResetService(db,b).reset();assert not s.all() and not PortfolioHistory(db).months()
    b.restore(saved);assert len(s.all())==1 and len(PortfolioHistory(db).months())==1
    corrupt=tmp_path/'bad.sqlite3';corrupt.write_bytes(saved.read_bytes())
    with closing(sqlite3.connect(corrupt)) as con:con.execute('UPDATE investment_positions SET balance_cents=1');con.commit()
    with pytest.raises(ValueError,match='histórico'):validate_backup(corrupt)
