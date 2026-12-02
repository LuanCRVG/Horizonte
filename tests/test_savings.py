import sqlite3
from contextlib import closing
import pytest
from horizonte.db import Database, MIGRATIONS, APP_ID,SCHEMA_VERSION
from horizonte.services.savings import SavingsService, progress
from horizonte.services.backup import BackupService, validate_backup
from horizonte.services.reset import ResetService
from test_local_sync import sync, send
from test_mobile_management import command


def test_records_actual_total_and_freezes_reference_without_money_movements(db):
    service=SavingsService(db)
    ident=service.save('2024-01-01',1,288700,6000,100000)
    row=service.get(ident)
    assert row['planned_cents']==173220
    assert progress(service.all())['xp']==57
    # Mesmo que o percentual/sobra da tela mude, a correção só troca o guardado.
    service.save(None,None,None,None,173220,ident=ident,expected_revision=row['revision'])
    assert service.get(ident)['reserve_bps']==6000
    assert service.get(ident)['planned_cents']==173220
    stats=progress(service.all())
    assert stats['saved']==173220 and stats['completed']==1 and stats['xp']==100
    for table in ('entries','transfers','challenges','deposits'):
        assert db.conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0]==0
    with pytest.raises(ValueError):service.save('2024-01-01',1,288700,6000,0)
    with pytest.raises(ValueError):service.remove(ident,expected_revision=row['revision'])
    service.remove(ident,expected_revision=service.get(ident)['revision'])
    assert progress(service.all())['level']==1


def test_zero_partial_full_over_target_and_level_progress(db):
    service=SavingsService(db)
    for half,value in [(1,0),(2,5000)]:service.save('2024-01-01',half,10000,10000,value)
    for reference in ('2024-02-01','2024-03-01','2024-04-01'):service.save(reference,1,10000,10000,20000)
    stats=progress(service.all())
    assert stats['saved']==65000 and stats['credited']==35000
    assert stats['planned']==50000 and stats['xp']==350
    assert stats['completed']==3 and stats['level']==2 and stats['level_progress']==50
    assert stats['next_xp']==250


@pytest.mark.parametrize('changes',[dict(saved=-1),dict(saved=True),dict(half=3),dict(available=0),dict(reserve_bps=0),dict(reference='9999-01-01')])
def test_invalid_or_future_record_is_rejected(db, changes):
    args=dict(reference='2024-01-01',half=1,available=10000,reserve_bps=6000,saved=0);args.update(changes)
    with pytest.raises(ValueError):SavingsService(db).save(**args)
    assert not SavingsService(db).all()


def test_v7_migration_preserves_existing_account_and_backup(tmp_path):
    path=tmp_path/'v7.sqlite3'
    with closing(sqlite3.connect(path)) as con:
        con.executescript(''.join(MIGRATIONS[v] for v in range(1,8))+f'PRAGMA application_id={APP_ID};PRAGMA user_version=7;')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Preservar','Dinheiro',12345,'2024-01-01')");con.commit()
    db=Database(path)
    try:
        assert db.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert db.conn.execute('SELECT opening_cents FROM accounts').fetchone()[0]==12345
        assert not SavingsService(db).all()
        backups=list((tmp_path/'backups').glob('*.sqlite3'))
        assert backups and validate_backup(backups[0])['version']==7
    finally:db.close()


def test_backup_and_reset_include_habit_history(db):
    SavingsService(db).save('2024-01-01',1,10000,6000,3000)
    backup=BackupService(db);path=backup.create()
    assert validate_backup(path)['version']==SCHEMA_VERSION
    with sqlite3.connect(path) as con:assert con.execute('SELECT saved_cents FROM savings_records').fetchone()[0]==3000
    safety=ResetService(db,backup).reset()
    assert not SavingsService(db).all()
    with sqlite3.connect(safety) as con:assert con.execute('SELECT saved_cents FROM savings_records').fetchone()[0]==3000


def test_sync_idempotence_conflict_and_delete(sync):
    op=command('savings_records',reference_month='2024-01-01',half=1,available_cents=288700,reserve_bps=6000,saved_cents=100000)
    response=send(sync,op);assert response['results'][0]['status']=='applied'
    record=response['snapshot']['savings_records'][0]
    assert record['planned_cents']==173220 and record['_version']
    assert send(sync,op)['results']==response['results']
    stale=command('savings_records',target=record['id'],saved_cents=0);stale['base_version']=record['_version']
    service=SavingsService(sync[0].db)
    service.save(None,None,None,None,173220,ident=record['id'],expected_revision=record['revision'])
    assert send(sync,stale)['results'][0]['status']=='conflict'
    latest=sync[0].snapshot()['savings_records'][0]
    delete=command('savings_records','delete',target=record['id']);delete['base_version']=latest['_version']
    assert send(sync,delete)['results'][0]['status']=='applied'
    assert not service.all()
