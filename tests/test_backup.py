from pathlib import Path
import sqlite3
import pytest
from horizonte.db import APP_ID, Database
from horizonte.services.backup import BackupService, validate_backup


def test_backup_open_wal_and_restore(finance, entry):
    service = finance[0]
    entry()
    backup = BackupService(service.db)
    saved = backup.create()
    assert validate_backup(saved)['entries'] == 1
    entry(description='Depois do backup')
    assert len(service.entries('2024-01-01','2024-01-31')) == 2
    safety = backup.restore(saved)
    assert validate_backup(safety)['entries'] == 2
    assert len(service.entries('2024-01-01','2024-01-31')) == 1
    assert service.db.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_invalid_restore_preserves_current(finance, entry, tmp_path):
    service = finance[0]
    entry()
    invalid = tmp_path / 'broken.sqlite3'
    invalid.write_bytes(b'nao e sqlite')
    with pytest.raises(ValueError):
        BackupService(service.db).restore(invalid)
    assert len(service.entries('2024-01-01','2024-01-31')) == 1


def test_incompatible_backup(finance):
    backup = BackupService(finance[0].db)
    saved = backup.create()
    with sqlite3.connect(saved) as con:
        con.execute('PRAGMA user_version=999')
    with pytest.raises(ValueError, match='versão'):
        backup.restore(saved)


def test_restore_requires_safety_backup(finance, entry, monkeypatch):
    service = finance[0]
    backup = BackupService(service.db)
    saved = backup.create()
    entry()
    monkeypatch.setattr(backup, 'create', lambda **kwargs: (_ for _ in ()).throw(OSError('disk unavailable')))
    with pytest.raises(OSError):
        backup.restore(saved)
    assert len(service.entries('2024-01-01','2024-01-31')) == 1


def test_atomic_replace_failure_reopens_original(finance, entry, monkeypatch):
    import horizonte.services.backup as module
    service = finance[0]
    backup = BackupService(service.db)
    saved = backup.create()
    entry()
    actual = module.os.replace

    def fail_replace(src, dest):
        if Path(dest) == service.db.path:
            raise OSError('replacement denied')
        return actual(src, dest)
    monkeypatch.setattr(module.os, 'replace', fail_replace)
    with pytest.raises(OSError):
        backup.restore(saved)
    assert len(service.entries('2024-01-01','2024-01-31')) == 1


def test_failure_after_replacement_recovers_original(finance, entry, monkeypatch):
    import horizonte.services.backup as module
    service = finance[0]
    backup = BackupService(service.db)
    saved = backup.create()
    entry()
    actual = module.Database
    attempts = []

    def fail_first_open(path):
        attempts.append(path)
        if len(attempts) == 1:
            raise sqlite3.OperationalError('simulated reopen failure')
        return actual(path)
    monkeypatch.setattr(module, 'Database', fail_first_open)
    with pytest.raises(sqlite3.OperationalError):
        backup.restore(saved)
    assert len(attempts) == 2
    assert len(service.entries('2024-01-01','2024-01-31')) == 1
    assert service.db.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_migration_preserves_data_and_takes_prebackup(tmp_path, monkeypatch):
    import horizonte.db as module
    from horizonte.services.finance import FinanceService
    path = tmp_path / 'migration' / 'horizonte.sqlite3'
    old = Database(path)
    FinanceService(old).save_account('Original','Dinheiro',501,'2024-01-01')
    old.close()
    next_version = module.SCHEMA_VERSION + 1
    monkeypatch.setattr(module, 'SCHEMA_VERSION',next_version)
    monkeypatch.setitem(module.MIGRATIONS,next_version,'CREATE TABLE migration_marker(id INTEGER PRIMARY KEY);')
    migrated = Database(path)
    try:
        assert migrated.conn.execute('PRAGMA user_version').fetchone()[0] == next_version
        assert FinanceService(migrated).accounts()[0]['opening_cents'] == 501
        copies = list((path.parent / 'backups').glob('horizonte-pre-migracao-*.sqlite3'))
        assert len(copies) == 1
        assert validate_backup(copies[0])['accounts'] == 1
    finally:
        migrated.close()


def test_failed_migration_rolls_back_schema_and_version(tmp_path, monkeypatch):
    import horizonte.db as module
    path = tmp_path / 'failed-migration.sqlite3'
    old = Database(path)
    old.close()
    current_version = module.SCHEMA_VERSION
    monkeypatch.setattr(module,'SCHEMA_VERSION',current_version+1)
    monkeypatch.setitem(module.MIGRATIONS,current_version+1,'CREATE TABLE should_rollback(id INTEGER); INVALID SQL;')
    with pytest.raises(sqlite3.Error):
        Database(path)
    from contextlib import closing
    with closing(sqlite3.connect(path)) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0] == current_version
        assert not con.execute("SELECT name FROM sqlite_master WHERE name='should_rollback'").fetchone()


def test_daily_once_and_retention(finance):
    backup = BackupService(finance[0].db)
    finance[0].db.set_setting('backup_retention','2')
    assert backup.daily() is not None
    assert backup.daily() is None
    backup.create()
    backup.create()
    assert len(list(backup.folder.glob('horizonte-*.sqlite3'))) == 2


def test_failed_backup_is_never_published(finance, monkeypatch):
    import horizonte.db as module
    backup = BackupService(finance[0].db)
    def fail_publish(self, destination):
        raise OSError('no space')
    monkeypatch.setattr(module.Path, 'replace', fail_publish)
    with pytest.raises(OSError):
        backup.create()
    assert not list(backup.folder.glob('*.sqlite3'))
    assert not list(backup.folder.glob('*.partial'))
    assert not finance[0].db.get_setting('last_backup')


def test_newer_database_never_migrated_or_erased(tmp_path):
    path = tmp_path / 'newer.sqlite3'
    with sqlite3.connect(path) as con:
        con.execute('CREATE TABLE preserved(value TEXT)')
        con.execute("INSERT INTO preserved VALUES ('stay')")
        con.execute(f'PRAGMA application_id={APP_ID}')
        con.execute('PRAGMA user_version=999')
    with pytest.raises(ValueError):
        Database(path)
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT value FROM preserved').fetchone()[0] == 'stay'


def test_v1_upgrade_and_restore_migrate_without_losing_data(tmp_path):
    from contextlib import closing
    from horizonte.db import MIGRATIONS
    from horizonte.services.finance import FinanceService
    from horizonte.services.challenges import ChallengeService
    from horizonte.challenge_rules import Plan
    legacy = tmp_path/'legacy.sqlite3'
    with closing(sqlite3.connect(legacy)) as con:
        con.executescript(MIGRATIONS[1]+f'PRAGMA application_id={APP_ID}; PRAGMA user_version=1;')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Antiga','Dinheiro',12345,'2024-01-01')")
        con.commit()
    assert validate_backup(legacy)['version']==1
    current = Database(tmp_path/'live'/'horizonte.sqlite3')
    try:
        finance = FinanceService(current)
        finance.save_account('Atual','Dinheiro',999,'2024-01-01')
        challenge = ChallengeService(current)
        plan = Plan('2024-01-01',2)
        challenge.save('Atual','',plan,'preserve-current',preview_token=challenge.preview(plan)['token'])
        backup = BackupService(current)
        safety = backup.restore(legacy)
        assert finance.accounts()[0]['opening_cents']==12345
        from horizonte.db import SCHEMA_VERSION
        assert current.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert challenge.all()==[]
        assert validate_backup(safety)['version']==SCHEMA_VERSION
        backup.restore(safety)
        assert finance.accounts()[0]['name']=='Atual'
        assert len(challenge.all())==1
    finally:
        current.close()


def test_v2_migration_preserves_challenge_deposits_and_takes_backup(tmp_path):
    from contextlib import closing
    from horizonte.db import MIGRATIONS,SCHEMA_VERSION
    from horizonte.services.challenges import ChallengeService
    path=tmp_path/'legacy-v2'/'horizonte.sqlite3';path.parent.mkdir()
    with closing(sqlite3.connect(path)) as con:
        con.executescript(MIGRATIONS[1]+MIGRATIONS[2]+f'PRAGMA application_id={APP_ID};PRAGMA user_version=2;')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Original','Dinheiro',12345,'2024-01-01')")
        con.execute("INSERT INTO challenges(request_key,name,start_month,duration,mode,first_cents,increment_cents,target_cents,due_day) VALUES ('old','Reserva','2024-01-01',1,'fixed',5000,0,0,0)")
        con.execute("INSERT INTO installments(challenge_id,reference_month,due_date,planned_cents) VALUES (1,'2024-01-01','2024-01-31',5000)")
        con.execute("INSERT INTO deposits(request_key,installment_id,amount_cents,actual_date,mode) VALUES ('saved',1,2500,'2024-01-15','progress')")
        con.commit()
    db=Database(path)
    try:
        assert db.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert ChallengeService(db).totals(1)['actual']==2500
        assert db.conn.execute('SELECT opening_cents FROM accounts').fetchone()[0]==12345
        copies=list((path.parent/'backups').glob('horizonte-pre-migracao-*.sqlite3'))
        assert len(copies)==1 and validate_backup(copies[0])['version']==2
    finally:db.close()
def test_restore_preserves_local_theme_preference(db):
    from horizonte.services.backup import BackupService
    backup=BackupService(db)
    db.set_setting('theme','light');copy=backup.create()
    db.set_setting('theme','dark');backup.restore(copy)
    assert db.get_setting('theme')=='dark'

