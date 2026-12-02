"""Baixa de ocorrências sem duplicação, com revisão e rollback."""
from datetime import date,timedelta
import sqlite3
import pytest
from horizonte.services.planning import PlanningService


@pytest.mark.parametrize('kind,value,delta',[('expense',10000,-10000),('income',20000,20000)])
def test_settlement_preserves_identity_and_updates_balance_once(finance,entry,kind,value,delta):
    f,a,_,income,expense=finance
    ident=entry(kind=kind,category_id=income if kind=='income' else expense,value=value,status='pending',paid=None)
    before=PlanningService(f).until(date.today().isoformat(),account_id=a)
    f.settle_entry(ident,value,'2024-01-11',expected_revision=1)
    row=f.entry(ident)
    assert row['status']=='paid' and row['paid_date']=='2024-01-11'
    assert row['revision']==2 and f.balances()[0]['balance']==100000+delta
    assert len(f.entries('2024-01-01','2024-01-31'))==1
    assert PlanningService(f).until(date.today().isoformat(),account_id=a)['projected']==before['projected']
    with pytest.raises(ValueError,match='já foi'):f.settle_entry(ident,value,'2024-01-11',expected_revision=1)
    assert f.balances()[0]['balance']==100000+delta
    assert f.db.conn.execute("SELECT count(*) FROM audit WHERE action='settled'").fetchone()[0]==1


def test_settlement_rejects_stale_form_and_deleted_entry(finance,entry):
    f=finance[0];ident=entry(status='pending',paid=None)
    f.db.conn.execute('UPDATE entries SET revision=revision+1 WHERE id=?',(ident,))
    with pytest.raises(ValueError,match='mudou'):f.settle_entry(ident,10000,'2024-01-11',expected_revision=1)
    assert f.entry(ident)['status']=='pending'
    f.delete_entry(ident)
    with pytest.raises(ValueError,match='disponível'):f.settle_entry(ident,10000,'2024-01-11',expected_revision=2)


@pytest.mark.parametrize('value,when',[(0,'2024-01-11'),(-1,'2024-01-11'),(10000,'2023-12-31'),(10000,(date.today()+timedelta(days=1)).isoformat())])
def test_invalid_settlement_leaves_pending(finance,entry,value,when):
    f=finance[0];ident=entry(status='pending',paid=None)
    with pytest.raises(ValueError):f.settle_entry(ident,value,when,expected_revision=1)
    assert f.entry(ident)['status']=='pending' and f.entry(ident)['revision']==1


def test_settlement_rolls_back_if_final_audit_fails(finance,entry):
    f=finance[0];ident=entry(status='pending',paid=None)
    f.db.conn.executescript("CREATE TRIGGER fail_settle BEFORE INSERT ON audit WHEN NEW.action='settled' BEGIN SELECT RAISE(ABORT,'simulated failure'); END;")
    with pytest.raises(sqlite3.IntegrityError):f.settle_entry(ident,10000,'2024-01-11',expected_revision=1)
    assert f.entry(ident)['status']=='pending' and f.entry(ident)['paid_date'] is None
    assert f.balances()[0]['balance']==100000


def test_different_actual_amount_affects_only_one_recurring_occurrence(finance):
    from horizonte.services.recurrences import RecurrenceService,month
    f,a,_,_,category=finance;today=date.today().isoformat()
    recurrence=RecurrenceService(f.db)
    ident=recurrence.create(dict(description='Conta mensal',kind='expense',value=10000,account_id=a,category_id=category,due=today,status='pending',paid=None,request_key='monthly-settle'),date.today().day,'monthly-settle')
    rows=f.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month',(ident,)).fetchall()
    f.settle_entry(rows[0]['id'],9900,today,expected_revision=rows[0]['revision'])
    settled=f.entry(rows[0]['id'])
    assert settled['id']==rows[0]['id'] and settled['series_id']==ident and settled['occurrence_month']==month(today)
    assert settled['amount_cents']==9900 and settled['is_exception']==1
    assert all(f.entry(r['id'])['amount_cents']==10000 and f.entry(r['id'])['status']=='pending' for r in rows[1:])
    assert recurrence.latest_rule(ident)['amount_cents']==10000


def test_kind_filter_keeps_totals_scoped_to_selected_type(finance,entry):
    f,_,_,income,_=finance
    entry(description='Conta',status='pending',paid=None)
    entry(description='Salário',kind='income',category_id=income,value=20000,status='pending',paid=None)
    assert [r['description'] for r in f.entries('2024-01-01','2024-01-31',kind='income')]==['Salário']
    assert [r['description'] for r in f.entries('2024-01-01','2024-01-31',kind='expense')]==['Conta']
