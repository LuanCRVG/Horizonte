import sqlite3
from contextlib import closing
import pytest
from horizonte.db import APP_ID, Database, MIGRATIONS, SCHEMA_VERSION
from horizonte.services.backup import BackupService, validate_backup
from horizonte.services.finance import FinanceService
from horizonte.services.reset import ResetService


def test_category_style_persists_without_changing_finances(finance, entry):
    f, account, _, _, category = finance
    ident = entry()
    before = dict(f.entry(ident)); balance = f.balances()[0]['balance']
    f.save_category('Medicamentos', 'expense', category, icon_key='pill', color='#16a34a')
    row = next(c for c in f.categories() if c['id'] == category)
    assert (row['icon_key'], row['color']) == ('pill', '#16A34A')
    f.save_category('Saúde', 'expense', category)
    assert next(c for c in f.categories() if c['id'] == category)['icon_key'] == 'pill'
    after = dict(f.entry(ident))
    assert after.pop('category_name') == 'Saúde'
    before.pop('category_name')
    assert after == before and f.balances()[0]['balance'] == balance
    with pytest.raises(ValueError):
        f.save_category('Saúde', 'income', category, icon_key='heart', color='#FF0000')


@pytest.mark.parametrize('icon,color', [('unknown','#2563EB'), ('pill','blue'), ('pill','#fff'), ('pill','#12345G'), ([], '#2563EB')])
def test_invalid_style_is_atomic(finance, icon, color):
    f, _, _, _, category = finance
    before = [dict(c) for c in f.categories()]
    with pytest.raises(ValueError):
        f.save_category('Mudança inválida', 'expense', category, icon_key=icon, color=color)
    assert [dict(c) for c in f.categories()] == before


def test_v4_upgrade_and_restore_preserve_categories_and_entries(tmp_path):
    path = tmp_path/'legacy/horizonte.sqlite3'; path.parent.mkdir()
    with closing(sqlite3.connect(path)) as con:
        for version in range(1, 5):con.executescript(MIGRATIONS[version])
        con.execute(f'PRAGMA application_id={APP_ID}');con.execute('PRAGMA user_version=4')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Teste','Corrente',12345,'2024-01-01')")
        con.execute("INSERT INTO categories(name,kind) VALUES ('Saúde','expense')")
        con.execute("INSERT INTO entries(request_key,description,kind,amount_cents,account_id,category_id,due_date,status) VALUES ('old','Remédio','expense',987,1,1,'2024-01-15','pending')")
        con.commit()
    db = Database(path)
    try:
        f = FinanceService(db); backup = BackupService(db)
        previous = next((path.parent/'backups').glob('horizonte-pre-migracao-*.sqlite3'))
        assert validate_backup(previous)['version'] == 4
        assert db.conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        category = f.categories()[0]
        assert (category['id'],category['icon_key'],category['color']) == (1,'tag','#2563EB')
        assert f.entry(1)['amount_cents'] == 987 and f.entry(1)['category_id'] == 1
        f.save_category('Saúde','expense',1,icon_key='pill',color='#16A34A')
        saved=backup.create(); assert validate_backup(saved)['version']==SCHEMA_VERSION
        ResetService(db,backup).reset(); assert not f.categories()
        backup.restore(saved); assert f.categories()[0]['icon_key']=='pill'
        backup.restore(previous); assert f.categories()[0]['icon_key']=='tag'
        assert f.entry(1)['amount_cents']==987
    finally:db.close()


def test_corrupt_category_style_backup_rejected(finance, tmp_path):
    f=finance[0]; saved=BackupService(f.db).create()
    with closing(sqlite3.connect(saved)) as con:
        con.execute('PRAGMA ignore_check_constraints=ON')
        con.execute("UPDATE categories SET color='#nothex'");con.commit()
    with pytest.raises(ValueError):validate_backup(saved)
