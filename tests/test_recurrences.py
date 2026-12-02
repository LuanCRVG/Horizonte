from datetime import date
import sqlite3
import uuid
import pytest
from horizonte.services.recurrences import RecurrenceService,RuleValues,month_add,month,due_date


def start_month():return month_add(month(date.today().isoformat()),1)


def make(finance,*,start='2024-01-01',day=30,end='2024-03-01',paid=False):
    f,a,b,income,expense=finance
    key=uuid.uuid4().hex
    fields=dict(description='Conta mensal',kind='expense',value=10000,account_id=a,category_id=expense,due=due_date(start,day),status='paid' if paid else 'pending',paid='2024-01-20' if paid else None,notes='',request_key=key)
    s=RecurrenceService(f.db)
    ident=s.create(fields,day,key,end_month=end)
    return s,ident,fields


def occurrences(s,ident):return s.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month',(ident,)).fetchall()


def edit_entry(f,row,**changes):
    values=dict(description=row['description'],kind=row['kind'],value=row['amount_cents'],account_id=row['account_id'],category_id=row['category_id'],due=row['due_date'],status=row['status'],paid=row['paid_date'],notes=row['notes'],request_key=uuid.uuid4().hex,entry_id=row['id'],expected_revision=row['revision'])
    values.update(changes);return f.save_entry(**values)


def test_monthly_30_and_last_day_recover_after_february(finance):
    s,ident,_=make(finance)
    assert [r['due_date'] for r in occurrences(s,ident)]==['2024-01-30','2024-02-29','2024-03-30']
    assert due_date('2023-02-01',30)=='2023-02-28'
    assert due_date('2024-03-01',0)=='2024-03-31'
    assert due_date('2100-02-01',0)=='2100-02-28'


def test_generation_idempotence_and_paid_only_first(finance):
    s,ident,fields=make(finance,paid=True)
    assert s.create(fields,30,s.get(ident)['request_key'],end_month='2024-03-01')==ident
    for _ in range(3):s.generate_through('2024-08-01')
    rows=occurrences(s,ident)
    assert len(rows)==3 and [r['status'] for r in rows]==['paid','pending','pending']
    assert sum(r['amount_cents'] for r in rows if r['status']=='paid')==10000


def test_one_off_edit_delete_and_paid_are_preserved(finance):
    f=finance[0];start=start_month()
    s,ident,_=make(finance,start=start,day=15,end=month_add(start,3))
    rows=occurrences(s,ident)
    edit_entry(f,rows[0],status='paid',paid=date.today().isoformat())
    edit_entry(f,rows[1],value=15000)
    f.delete_entry(rows[2]['id'])
    values=RuleValues('Nova conta','expense',20000,finance[1],finance[4],15)
    preview=s.preview(ident,start,values,end_month=month_add(start,3))
    assert preview['preserved']==3
    s.change_future(ident,start,values,'change',preview_token=preview['token'],end_month=month_add(start,3))
    after=occurrences(s,ident)
    assert after[0]['status']=='paid' and after[0]['amount_cents']==10000
    assert after[1]['amount_cents']==15000 and after[1]['is_exception']
    assert after[2]['deleted_at'] and after[2]['is_exception']
    assert after[3]['amount_cents']==20000 and not after[3]['is_exception']
    s.generate_through(month_add(start,10));assert len(occurrences(s,ident))==4


def test_stop_and_restart_reuses_cancelled_keys_but_not_individual_deletions(finance):
    f=finance[0];start=start_month()
    s,ident,_=make(finance,start=start,day=15,end=month_add(start,2))
    rows=occurrences(s,ident);f.delete_entry(rows[1]['id'])
    preview=s.preview(ident,start,stop=True)
    s.change_future(ident,start,None,'stop',preview_token=preview['token'],stop=True)
    assert all(r['deleted_at'] for r in occurrences(s,ident))
    assert s.generate_through(month_add(start,12))==0
    values=RuleValues('Retomada','expense',20000,finance[1],finance[4],15)
    preview=s.preview(ident,start,values,end_month=month_add(start,2))
    s.change_future(ident,start,values,'restart',preview_token=preview['token'],end_month=month_add(start,2))
    after=occurrences(s,ident)
    assert [r['id'] for r in after]==[r['id'] for r in rows]
    assert not after[0]['deleted_at'] and after[1]['deleted_at'] and not after[2]['deleted_at']


def test_stale_preview_and_atomic_rollback(finance):
    f=finance[0];start=start_month();s,ident,_=make(finance,start=start,day=15,end=month_add(start,1))
    values=RuleValues('Ajuste','expense',20000,finance[1],finance[4],15)
    preview=s.preview(ident,start,values)
    edit_entry(f,occurrences(s,ident)[0],status='paid',paid=date.today().isoformat())
    with pytest.raises(ValueError,match='mudaram'):s.change_future(ident,start,values,'stale',preview_token=preview['token'])
    preview=s.preview(ident,start,values)
    f.db.conn.executescript("CREATE TRIGGER reject_future BEFORE UPDATE ON entries WHEN NEW.amount_cents=20000 BEGIN SELECT RAISE(ABORT,'simulated failure'); END;")
    before=[dict(r) for r in f.db.conn.execute('SELECT * FROM recurring_rules')]
    with pytest.raises(sqlite3.IntegrityError):s.change_future(ident,start,values,'rollback',preview_token=preview['token'])
    assert [dict(r) for r in f.db.conn.execute('SELECT * FROM recurring_rules')]==before
    assert occurrences(s,ident)[1]['amount_cents']==10000


def test_creation_is_atomic_if_generation_fails(finance):
    f=finance[0]
    f.db.conn.executescript("CREATE TRIGGER reject_feb BEFORE INSERT ON entries WHEN NEW.due_date='2024-02-15' BEGIN SELECT RAISE(ABORT,'simulated failure'); END;")
    with pytest.raises(sqlite3.IntegrityError):make(finance,day=15)
    assert f.db.conn.execute('SELECT count(*) FROM recurring_series').fetchone()[0]==0
    assert f.db.conn.execute('SELECT count(*) FROM entries').fetchone()[0]==0


def test_active_recurrence_blocks_archival_until_stopped(finance):
    f=finance[0];start=start_month();s,ident,_=make(finance,start=start,day=15,end=None)
    with pytest.raises(ValueError,match='recorrência ativa'):f.remove_or_archive('accounts',finance[1])
    with pytest.raises(ValueError,match='recorrência ativa'):f.remove_or_archive('categories',finance[4])
    preview=s.preview(ident,start,stop=True)
    s.change_future(ident,start,None,'stop-first',preview_token=preview['token'],stop=True)
    assert f.remove_or_archive('accounts',finance[1])=='archived'


def test_querying_future_date_generates_receipts_without_duplicates(finance):
    from horizonte.services.planning import PlanningService
    f,a,b,income,expense=finance;start=start_month()
    key=uuid.uuid4().hex;s=RecurrenceService(f.db)
    fields=dict(description='Salário 15',kind='income',value=200000,account_id=a,category_id=income,due=due_date(start,15),status='pending',paid=None,request_key=key)
    ident=s.create(fields,15,key)
    later=month_add(start,18);cutoff=due_date(later,15)
    planning=PlanningService(f)
    first=planning.until(cutoff);second=planning.until(cutoff)
    assert first['income']==second['income']==19*200000
    assert len(occurrences(s,ident))==19


def test_converting_historical_entry_does_not_invent_past_bills(finance,entry):
    f=finance[0];ident=entry(description='Histórico original',value=10000)
    original=f._get(f.db.conn,'entries',ident)
    key='convert-historical';s=RecurrenceService(f.db)
    fields=dict(description=original['description'],kind=original['kind'],value=original['amount_cents'],account_id=original['account_id'],category_id=original['category_id'],due=original['due_date'],status=original['status'],paid=original['paid_date'],request_key=key,entry_id=ident,expected_revision=original['revision'])
    series=s.create(fields,10,key)
    rows=occurrences(s,series)
    assert rows[0]['id']==ident and rows[0]['status']=='paid'
    assert all(r['occurrence_month']>month(date.today().isoformat()) for r in rows[1:])
    assert sum(r['status']=='paid' for r in rows)==1


def test_backup_restores_rules_occurrences_and_budgets(finance):
    from horizonte.services.backup import BackupService
    from horizonte.services.budgets import BudgetService
    f=finance[0];start=start_month();s,ident,_=make(finance,start=start,day=15,end=month_add(start,2))
    budget=BudgetService(f.db);budget.save(start,finance[4],50000)
    backup=BackupService(f.db);saved=backup.create()
    preview=s.preview(ident,start,stop=True);s.change_future(ident,start,None,'stop-after-copy',preview_token=preview['token'],stop=True)
    budget.remove(start,finance[4]);backup.restore(saved)
    s.generate_through(month_add(start,2))
    assert len(occurrences(s,ident))==3 and all(not r['deleted_at'] for r in occurrences(s,ident))
    assert budget.list(start)[0]['limit_cents']==50000
