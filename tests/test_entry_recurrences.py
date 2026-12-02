from contextlib import closing
import sqlite3
import uuid

import pytest

from horizonte.db import APP_ID, Database, MIGRATIONS, SCHEMA_VERSION
from horizonte.services.backup import BackupService, validate_backup
from horizonte.services.entry_recurrences import EntryRecurrenceService
from horizonte.services.finance import FinanceService
from horizonte.services.fortnight_reports import FortnightReportService
from horizonte.services.recurrences import RecurrenceService, RuleValues, due_date, installment_values, month_add
from horizonte.services.reset import ResetService


def plan(finance, mode='monthly', *, start='2092-01-01', count=4, basis='total', kind='expense'):
    f,a,b,income,expense=finance
    s=RecurrenceService(f.db);key=uuid.uuid4().hex
    fields=dict(description='Compra',kind=kind,value=10000,account_id=a,
        category_id=income if kind=='income' else expense,due=due_date(start,31),status='pending',paid=None,request_key=key)
    ident=s.create_installments(fields,count,basis,key) if mode=='installments' else s.create(fields,31,key,end_month=month_add(start,count-1))
    s.generate_through(month_add(start,count-1))
    return f,s,ident


def rows(s,ident):
    return s.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month',(ident,)).fetchall()


def changes(row,**updates):
    values=dict(description=row['description'],kind=row['kind'],value=row['amount_cents'],account_id=row['account_id'],category_id=row['category_id'],due=row['due_date'],status=row['status'],paid=row['paid_date'],notes=row['notes'],entry_id=row['id'],expected_revision=row['revision'],request_key=uuid.uuid4().hex)
    values.update(updates);return values


@pytest.mark.parametrize('value,count,basis,expected',[(10000,3,'total',(10000,3333,3334)),(10000,3,'each',(30000,10000,10000)),(3,3,'total',(3,1,1))])
def test_installment_arithmetic(value,count,basis,expected):
    assert installment_values(value,count,basis)==expected


@pytest.mark.parametrize('value,count,basis',[(1,3,'total'),(100,True,'total'),(100,1,'total'),(100,601,'each'),(100,3,'invalid'),(99999999999999,2,'each')])
def test_invalid_installment_inputs(value,count,basis):
    with pytest.raises(ValueError):installment_values(value,count,basis)


@pytest.mark.parametrize('kind',['expense','income'])
def test_installments_exact_total_leap_dates_reports_and_idempotence(finance,kind):
    f,s,ident=plan(finance,'installments',count=3,kind=kind)
    data=rows(s,ident)
    assert [r['due_date'] for r in data]==['2092-01-31','2092-02-29','2092-03-31']
    assert [r['amount_cents'] for r in data]==[3333,3333,3334]
    assert [r['installment_number'] for r in data]==[1,2,3]
    assert [r['description'] for r in data]==['Compra (1/3)','Compra (2/3)','Compra (3/3)']
    assert all(r['status']=='pending' for r in data)
    for _ in range(2):s.generate_through('2094-12-01')
    assert [r['id'] for r in rows(s,ident)]==[r['id'] for r in data]
    report=FortnightReportService(f.db).build('2092-03-01',account_id=finance[1])
    assert report.totals[kind+'_pending']==3334
    assert len({r['request_key'] for r in data})==3


def test_installment_create_failure_rolls_back_and_conversion_preserves_id(finance,entry):
    f=finance[0];original=entry(status='pending',paid=None)
    before=f.entry(original)
    values=changes(before,due='2092-01-31',value=10000)
    s=RecurrenceService(f.db)
    f.db.conn.execute("CREATE TRIGGER reject_second BEFORE INSERT ON entries WHEN NEW.due_date='2092-02-29' BEGIN SELECT RAISE(ABORT,'failure'); END")
    with pytest.raises(sqlite3.IntegrityError):s.create_installments(values,3,'total',values['request_key'])
    assert not f.db.conn.execute('SELECT 1 FROM recurring_series').fetchone()
    assert f.entry(original)['amount_cents']==before['amount_cents']
    f.db.conn.execute('DROP TRIGGER reject_second')
    ident=s.create_installments(values,3,'total',values['request_key'])
    assert rows(s,ident)[0]['id']==original
    assert s.create_installments(values,3,'total',values['request_key'])==ident
    assert len(rows(s,ident))==3


@pytest.mark.parametrize('mode',['monthly','installments'])
def test_reschedule_current_and_future_preserves_finite_end_and_values(finance,mode):
    f,s,ident=plan(finance,mode)
    before=rows(s,ident);service=EntryRecurrenceService(f.db)
    values=changes(before[0],due='2092-01-15')
    preview=service.preview_due(before[0]['id'],values['due'],expected_revision=before[0]['revision'])
    service.save_due(values,preview_token=preview['token'])
    after=rows(s,ident)
    assert [r['due_date'] for r in after]==['2092-01-15','2092-02-15','2092-03-15','2092-04-15']
    assert [r['amount_cents'] for r in after]==[r['amount_cents'] for r in before]
    assert [r['id'] for r in after]==[r['id'] for r in before]
    assert s.generate_through('2095-12-01')==0 and len(rows(s,ident))==4
    service.save_due(values,preview_token=preview['token'])
    assert [r['revision'] for r in rows(s,ident)]==[r['revision'] for r in after]


def test_reschedule_preserves_later_rule_values_and_protected_entries(finance):
    f,s,ident=plan(finance,count=6)
    future=RuleValues('Futuro mais caro','expense',20000,finance[1],finance[4],31)
    p=s.preview(ident,'2092-03-01',future,end_month='2092-06-01')
    s.change_future(ident,'2092-03-01',future,'later-rule',preview_token=p['token'],end_month='2092-06-01')
    before=rows(s,ident)
    f.save_entry(**changes(before[1],status='paid',paid='2024-01-20'))
    f.save_entry(**changes(before[2],value=23000))
    f.db.conn.execute("UPDATE entries SET due_date='2024-01-01' WHERE id=?",(before[3]['id'],))
    before=rows(s,ident);service=EntryRecurrenceService(f.db)
    values=changes(before[0],due='2092-01-20',description='Só este',value=12000)
    preview=service.preview_due(before[0]['id'],values['due'],expected_revision=before[0]['revision'])
    assert preview['preserved']==3
    service.save_due(values,preview_token=preview['token'])
    after=rows(s,ident)
    assert [dict(r) for r in after[1:4]]==[dict(r) for r in before[1:4]]
    assert after[4]['amount_cents']==20000 and after[4]['description']=='Futuro mais caro'
    assert after[4]['due_date']=='2092-05-20' and after[5]['due_date']=='2092-06-20'
    assert after[0]['description']=='Só este' and after[0]['amount_cents']==12000


def test_reschedule_stale_preview_and_midway_failure_leave_current_unchanged(finance):
    f,s,ident=plan(finance);before=rows(s,ident);service=EntryRecurrenceService(f.db)
    values=changes(before[0],due='2092-01-20')
    preview=service.preview_due(before[0]['id'],values['due'],expected_revision=before[0]['revision'])
    f.save_entry(**changes(before[1],value=12000))
    with pytest.raises(ValueError,match='mudou'):service.save_due(values,preview_token=preview['token'])
    assert f.entry(before[0]['id'])['due_date']=='2092-01-31'
    preview=service.preview_due(before[0]['id'],values['due'],expected_revision=before[0]['revision'])
    prior_rules=[tuple(r) for r in f.db.conn.execute('SELECT * FROM recurring_rules')]
    f.db.conn.execute(f"CREATE TRIGGER reject_due BEFORE UPDATE ON entries WHEN NEW.id={before[2]['id']} BEGIN SELECT RAISE(ABORT,'failure'); END")
    with pytest.raises(sqlite3.IntegrityError):service.save_due(values,preview_token=preview['token'])
    assert f.entry(before[0]['id'])['due_date']=='2092-01-31'
    assert prior_rules==[tuple(r) for r in f.db.conn.execute('SELECT * FROM recurring_rules')]


@pytest.mark.parametrize('mode',['monthly','installments'])
def test_delete_series_removes_pending_adjustments_preserves_other_paid_and_overdue(finance,mode):
    f,s,ident=plan(finance,mode,count=5);data=rows(s,ident)
    f.save_entry(**changes(data[1],value=1700))
    f.save_entry(**changes(data[2],status='paid',paid='2024-01-20'))
    f.db.conn.execute("UPDATE entries SET due_date='2024-01-01' WHERE id=?",(data[3]['id'],))
    data=rows(s,ident);service=EntryRecurrenceService(f.db)
    p=service.preview_delete(data[0]['id'],expected_revision=data[0]['revision'])
    assert len(p['delete_ids'])==2 and p['preserved']==2
    service.delete(data[0]['id'],expected_revision=data[0]['revision'],request_key='delete-series',preview_token=p['token'])
    after=rows(s,ident)
    assert [bool(r['deleted_at']) for r in after]==[True,True,False,False,True]
    assert after[2]['status']=='paid' and after[3]['due_date']=='2024-01-01'
    assert s.generate_through('2099-01-01')==0 and len(rows(s,ident))==5
    service.delete(data[0]['id'],expected_revision=data[0]['revision'],request_key='delete-series',preview_token=p['token'])


def test_delete_stale_revision_and_atomic_rollback(finance):
    f,s,ident=plan(finance);data=rows(s,ident);service=EntryRecurrenceService(f.db)
    p=service.preview_delete(data[0]['id'],expected_revision=data[0]['revision'])
    f.save_entry(**changes(data[1],status='paid',paid='2024-01-20'))
    with pytest.raises(ValueError,match='mudou'):service.delete(data[0]['id'],expected_revision=data[0]['revision'],request_key='stale',preview_token=p['token'])
    assert f.entry(data[0]['id'])
    p=service.preview_delete(data[0]['id'],expected_revision=data[0]['revision'])
    f.db.conn.execute(f"CREATE TRIGGER reject_delete BEFORE UPDATE ON entries WHEN NEW.id={data[2]['id']} AND NEW.deleted_at IS NOT NULL BEGIN SELECT RAISE(ABORT,'failure'); END")
    with pytest.raises(sqlite3.IntegrityError):service.delete(data[0]['id'],expected_revision=data[0]['revision'],request_key='failed',preview_token=p['token'])
    assert all(not r['deleted_at'] for r in rows(s,ident))


def test_v3_migration_keeps_monthly_series_and_prebackup(tmp_path):
    path=tmp_path/'old.sqlite3'
    with closing(sqlite3.connect(path)) as con:
        con.executescript(''.join(MIGRATIONS[v] for v in (1,2,3))+f'PRAGMA application_id={APP_ID}; PRAGMA user_version=3;')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Original','Corrente',10000,'2024-01-01')")
        con.execute("INSERT INTO categories(name,kind) VALUES ('Casa','expense')")
        con.execute("INSERT INTO recurring_series(request_key) VALUES ('old')")
        con.execute("INSERT INTO recurring_rules(series_id,start_month,description,kind,amount_cents,account_id,category_id,due_day) VALUES (1,'2092-01-01','Original','expense',12345,1,1,15)")
        con.commit()
    db=Database(path)
    try:
        assert db.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert RecurrenceService(db).get(1)['mode']=='monthly'
        previous=next((path.parent/'backups').glob('horizonte-pre-migracao-*.sqlite3'))
        assert validate_backup(previous)['version']==3
        RecurrenceService(db).generate_through('2092-01-01')
        assert db.conn.execute('SELECT amount_cents FROM entries').fetchone()[0]==12345
        BackupService(db).restore(previous)
        assert db.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert RecurrenceService(db).get(1)['mode']=='monthly'
        RecurrenceService(db).generate_through('2092-01-01')
        assert db.conn.execute('SELECT count(*) FROM entries').fetchone()[0]==1
    finally:db.close()


def test_installment_backup_restore_and_reset(finance):
    f,s,ident=plan(finance,'installments',count=3);backup=BackupService(f.db)
    saved=backup.create();original=[dict(r) for r in rows(s,ident)]
    assert validate_backup(saved)['version']==SCHEMA_VERSION
    ResetService(f.db,backup).reset();assert not s.all()
    backup.restore(saved)
    assert [dict(r) for r in rows(s,ident)]==original
    assert s.get(ident)['installment_total_cents']==10000
    with pytest.raises(ValueError,match='parcelas'):
        s.preview(ident,'2092-02-01',RuleValues('Não estender','expense',9999,finance[1],finance[4],15))


def test_full_600_installments_close_exactly_without_extending(finance):
    f,s,ident=plan(finance,'installments',count=600)
    data=rows(s,ident)
    assert len(data)==600 and sum(r['amount_cents'] for r in data)==10000
    assert data[-1]['installment_number']==600 and data[-1]['due_date']=='2141-12-31'
    assert s.generate_through('2142-12-01')==0


def test_corrupt_installment_backup_is_rejected_before_restore(finance):
    f,s,ident=plan(finance,'installments',count=3);backup=BackupService(f.db);saved=backup.create()
    with closing(sqlite3.connect(saved)) as con:
        con.execute('DROP TRIGGER installment_series_update')
        con.execute('UPDATE recurring_series SET installment_count=1')
        con.commit()
    with pytest.raises(ValueError,match='parcelamento'):backup.restore(saved)
    assert len(rows(s,ident))==3 and s.get(ident)['installment_count']==3
