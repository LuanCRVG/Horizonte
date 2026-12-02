from datetime import date
import sqlite3

import pytest

from horizonte.db import Database, SCHEMA_VERSION
from horizonte.demo import seed, seed_challenges, seed_recurring
from horizonte.services.backup import BackupService, validate_backup
from horizonte.services.finance import FinanceService
from horizonte.services.recurrences import RecurrenceService, month_add
from horizonte.services.reset import DATA_TABLES, ResetService


def records(db):
    return {table: [tuple(row) for row in db.conn.execute(f'SELECT * FROM {table} ORDER BY id')]
            for table in DATA_TABLES}


@pytest.fixture
def populated(db):
    seed(db); seed_challenges(db); seed_recurring(db)
    from horizonte.services.investments import InvestmentService
    InvestmentService(db).save(dict(symbol='CDB-TESTE',name='Posição fictícia',asset_class='renda_fixa',balance_cents=10000,principal_cents=9000))
    from horizonte.services.fixed_income import FixedIncomeService
    fixed=next(p for p in InvestmentService(db).all() if p['asset_class']=='renda_fixa')
    FixedIncomeService(db).save(fixed['id'],dict(operation='buy',traded_on='2024-01-01',amount_cents=100),expected_revision=fixed['revision'])
    from horizonte.services.investment_trades import InvestmentTradeService
    from horizonte.investments import units
    InvestmentTradeService(db).save(None,dict(operation='buy',traded_on='2024-01-01',quantity_units=units('1'),price_units=units('10')),expected_revision=None,new_position=dict(symbol='ALFA3',name='Ativo fictício',asset_class='acoes'))
    from horizonte.services.portfolio_history import PortfolioHistory
    PortfolioHistory(db).capture(InvestmentService(db).portfolio())
    from horizonte.services.savings import SavingsService
    SavingsService(db).save('2024-01-01',1,10000,6000,3000)
    from io import BytesIO
    from PIL import Image
    import hashlib
    from horizonte.services.receipts import ReceiptImage,ReceiptService
    data=BytesIO();Image.new('RGB',(20,30),'white').save(data,'PNG');content=data.getvalue()
    from horizonte.services.finance import FinanceService
    finance=FinanceService(db)
    row=db.conn.execute("SELECT e.*,a.reference_date FROM entries e JOIN accounts a ON a.id=e.account_id WHERE e.kind='expense' AND e.deleted_at IS NULL LIMIT 1").fetchone()
    if row['status']=='pending':finance.settle_entry(row['id'],row['amount_cents'],row['reference_date'],expected_revision=row['revision'])
    paid=row['id']
    ReceiptService(db).add(paid,[ReceiptImage('teste.png','image/png',content,hashlib.sha256(content).hexdigest())])
    recurrence = RecurrenceService(db)
    series = recurrence.all()[0]['id']
    start = month_add(date.today().replace(day=1).isoformat(), 1)
    preview = recurrence.preview(series, start, stop=True)
    recurrence.change_future(series, start, None, 'stop-before-reset', preview_token=preview['token'], stop=True)
    assert all(value for table,value in records(db).items() if not table.startswith('sync_')), 'Exercita todas as tabelas financeiras, inclusive históricos.'
    return db, BackupService(db)


def test_reset_all_data_backup_restore_and_start_again(populated, tmp_path):
    db, backup = populated
    db.set_setting('theme', 'dark')
    db.set_setting('backup_directory', str(tmp_path/'custom-backups'))
    db.set_setting('backup_retention', '1')
    db.set_setting('last_daily_backup', date.today().isoformat())
    previous = backup.create()
    original = records(db)
    safety = ResetService(db, backup).reset()
    assert safety.parent == backup.local_folder and 'pre-limpeza' in safety.name
    assert validate_backup(safety)['entries'] > 0 and previous.is_file()
    assert not any(records(db).values())
    assert db.get_setting('theme') == 'dark'
    assert db.get_setting('backup_directory') == str(tmp_path/'custom-backups')
    assert db.get_setting('backup_retention') == '1'
    assert db.get_setting('last_backup_path') == str(safety)
    assert db.get_setting('data_reset_at')
    assert not db.get_setting('planning_account') and not db.get_setting('last_daily_backup')
    assert not db.conn.execute('PRAGMA foreign_key_check').fetchall()
    assert db.conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert db.conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
    reopened = Database(db.path)
    try:
        assert not any(records(reopened).values())
        assert reopened.get_setting('data_reset_at')
    finally:
        reopened.close()
    finance = FinanceService(db)
    account = finance.save_account('Nova conta', 'Corrente', 0, '2024-01-01')
    category = finance.save_category('Nova categoria', 'expense')
    finance.save_entry(description='Primeira conta', kind='expense', value=1250,
                       account_id=account, category_id=category, due='2024-01-15',
                       status='pending', paid=None, request_key='new-after-reset')
    backup.create(); backup.create()  # Retenção de cópias comuns não apaga a cópia de segurança.
    assert safety.is_file()
    backup.restore(safety)
    assert records(db) == original and not db.get_setting('data_reset_at')
    assert db.get_setting('theme') == 'dark'


@pytest.mark.parametrize('stage', ['snapshot', 'validate_backup'])
def test_backup_failure_never_erases_data(populated, monkeypatch, stage):
    import horizonte.services.backup as module
    db, backup = populated
    before = records(db)
    def fail(*args, **kwargs):
        raise OSError('Falha simulada no backup')
    monkeypatch.setattr(module, stage, fail)
    with pytest.raises(OSError, match='simulada'):
        ResetService(db, backup).reset()
    assert records(db) == before and not db.get_setting('data_reset_at')


def test_midway_delete_failure_rolls_back_every_table(populated):
    db, backup = populated
    before = records(db)
    db.conn.execute("CREATE TRIGGER reject_reset BEFORE DELETE ON accounts BEGIN SELECT RAISE(ABORT,'simulated failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='simulated failure'):
        ResetService(db, backup).reset()
    assert records(db) == before and not db.get_setting('data_reset_at')
    assert validate_backup(next(backup.local_folder.glob('horizonte-pre-limpeza-*.sqlite3')))['entries'] > 0


def test_external_write_after_snapshot_cancels_reset(populated, monkeypatch):
    db, backup = populated
    original_create = backup.create
    def create_and_write(**kwargs):
        safety = original_create(**kwargs)
        other = Database(db.path)
        try:
            FinanceService(other).save_category('Alterada por outra conexão', 'income')
        finally:
            other.close()
        return safety
    monkeypatch.setattr(backup, 'create', create_and_write)
    before = records(db)
    with pytest.raises(ValueError, match='mudaram'):
        ResetService(db, backup).reset()
    after = records(db)
    assert len(after['categories']) == len(before['categories']) + 1
    assert all(after[table] == before[table] for table in DATA_TABLES if table not in ('categories', 'audit'))
    assert not db.get_setting('data_reset_at')


def test_reset_inside_transaction_rejected_before_backup(populated):
    db, backup = populated
    with db.transaction(), pytest.raises(ValueError, match='operação atual'):
        ResetService(db, backup).reset()
    assert not list(backup.local_folder.glob('horizonte-pre-limpeza-*.sqlite3'))
    assert all(value for table,value in records(db).items() if not table.startswith('sync_'))


def test_unknown_table_rejected_without_partial_reset(populated):
    db, backup = populated
    db.conn.execute('CREATE TABLE future_data(id INTEGER PRIMARY KEY)')
    before = records(db)
    with pytest.raises(ValueError, match='estrutura'):
        ResetService(db, backup).reset()
    assert records(db) == before


def test_empty_database_can_be_reset_twice(db):
    backup = BackupService(db)
    first = ResetService(db, backup).reset()
    second = ResetService(db, backup).reset()
    assert first != second and first.is_file() and second.is_file()
    assert not any(records(db).values())
