import sqlite3
import pytest
from horizonte.db import Database


def test_pending_does_not_change_balance(finance, entry):
    service, a, *_ = finance
    entry(status='pending', paid=None)
    assert service.balances('2024-01-31')[0]['balance'] == 100000
    data = service.summary('2024-01-01', '2024-01-31')
    assert data['expense'] == 0
    assert data['pending_expense'] == 10000
    assert data['balance'] == 120000


def test_paid_date_and_due_date_are_distinct(finance, entry):
    service = finance[0]
    entry(due='2024-01-31', paid='2024-02-02')
    assert service.summary('2024-01-01','2024-01-31')['expense'] == 0
    assert service.summary('2024-02-01','2024-02-29')['expense'] == 10000
    assert len(service.entries('2024-01-01','2024-01-31', basis='due')) == 1


def test_edit_and_delete_recompute_balance(finance, entry):
    service = finance[0]
    ident = entry()
    entry(entry_id=ident, value=15000)
    assert service.balances('2024-01-31')[0]['balance'] == 85000
    service.delete_entry(ident)
    assert service.balances('2024-01-31')[0]['balance'] == 100000
    assert service.entries('2024-01-01','2024-01-31') == []
    assert service.db.conn.execute('SELECT count(*) FROM entries').fetchone()[0] == 1


def test_double_submit_is_idempotent(finance, entry):
    service = finance[0]
    first = entry(request_key='same-click')
    second = entry(request_key='same-click')
    assert first == second
    assert len(service.entries('2024-01-01','2024-01-31')) == 1


def test_transfer_is_atomic_and_not_income_expense(finance):
    service, a, b, *_ = finance
    service.transfer(a,b,12345,'2024-01-05','Reserva','transfer-1')
    service.transfer(a,b,12345,'2024-01-05','Reserva','transfer-1')
    balances = {r['id']:r['balance'] for r in service.balances('2024-01-31')}
    assert balances == {a:87655,b:32345}
    data = service.summary('2024-01-01','2024-01-31')
    assert data['result'] == data['income'] == data['expense'] == 0
    assert data['balance'] == 120000
    assert len(service.transfers('2024-01-01','2024-01-31')) == 1


def test_failed_transfer_never_debits_source(finance):
    service, a, b, *_ = finance
    with pytest.raises(ValueError):
        service.transfer(a,99999,9999,'2024-01-05','','bad-target')
    assert service.balances('2024-01-31')[0]['balance'] == 100000
    assert not service.transfers('2024-01-01','2024-01-31')
    with pytest.raises(ValueError):
        service.transfer(a,a,9999,'2024-01-05','','same-account')


def test_transfer_void_is_idempotent(finance):
    service, a, b, *_ = finance
    ident = service.transfer(a,b,1000,'2024-01-01','','one')
    service.void_transfer(ident)
    service.void_transfer(ident)
    assert service.balances('2024-01-31')[0]['balance'] == 100000
    assert service.transfers('2024-01-01','2024-01-31')[0]['voided_at']


def test_archival_preserves_history_and_balance(finance, entry):
    service, a, _, _, expense = finance
    ident = entry()
    assert service.remove_or_archive('accounts',a) == 'archived'
    assert service.remove_or_archive('categories',expense) == 'archived'
    assert service.balances('2024-01-31')[0]['balance'] == 20000  # Reserva vem antes da conta arquivada
    assert sum(r['balance'] for r in service.balances('2024-01-31')) == 110000
    assert len(service.entries('2024-01-01','2024-01-31')) == 1
    with pytest.raises(ValueError):
        entry()
    entry(entry_id=ident, value=10001)  # Correção mantém a conta/categoria histórica.
    service.reactivate('accounts',a)
    service.reactivate('categories',expense)
    entry()


def test_unused_can_be_deleted_but_used_reference_cannot_change(finance, entry):
    service, a, _, _, expense = finance
    unused = service.save_category('Extra','expense')
    assert service.remove_or_archive('categories',unused) == 'deleted'
    entry()
    with pytest.raises(ValueError):
        service.save_account('Corrente','Corrente',0,'2024-01-01',a)
    with pytest.raises(ValueError):
        service.save_category('Casa','income',expense)


def test_no_movement_before_initial_balance(finance, entry):
    with pytest.raises(ValueError):
        entry(paid='2023-12-31')
    service, a, b, *_ = finance
    with pytest.raises(ValueError):
        service.transfer(a,b,100,'2023-12-31','','old')


def test_future_paid_is_rejected(entry):
    with pytest.raises(ValueError):
        entry(paid='9999-12-31')


def test_filters_and_totals(finance, entry):
    service, a, b, income, expense = finance
    entry(description='Aluguel')
    entry(description='Energia', value=12000, status='pending')
    entry(kind='income',category_id=income,value=90000,description='Trabalho')
    rows = service.entries('2024-01-01','2024-01-31',query='Ener',status='pending',category_id=expense,account_id=a)
    assert len(rows) == 1 and rows[0]['amount_cents'] == 12000
    assert not service.entries('2024-01-01','2024-01-31',account_id=b)
    data = service.summary('2024-01-01','2024-01-31')
    assert (data['income'],data['expense'],data['pending_expense'],data['result']) == (90000,10000,12000,80000)


def test_parameterized_search_does_not_execute_sql(finance, entry):
    entry(description="Mercado ' especial")
    service = finance[0]
    assert not service.entries('2024-01-01','2024-01-31',query="' OR 1=1 --")
    assert len(service.entries('2024-01-01','2024-01-31',query="' especial")) == 1


def test_portuguese_case_and_accent_search(finance, entry):
    entry(description='FARMÁCIA São João')
    assert len(finance[0].entries('2024-01-01','2024-01-31',query='farmacia sao')) == 1


def test_category_kind_and_fk_constraints(finance):
    service, a, b, income, expense = finance
    assert service.db.conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        with service.db.transaction() as con:
            con.execute("INSERT INTO transfers(request_key,source_id,target_id,amount_cents,date) VALUES ('fk',?,?,1,'2024-01-01')",(a,9999))
    assert not service.transfers('2024-01-01','2024-01-31')


def test_persistence_after_reopening(tmp_path):
    from horizonte.services.finance import FinanceService
    path = tmp_path / 'persist.sqlite3'
    db = Database(path)
    FinanceService(db).save_account('Dinheiro','Dinheiro',999,'2024-01-01')
    db.close()
    reopened = Database(path)
    try:
        assert FinanceService(reopened).balances('2024-01-31')[0]['balance'] == 999
    finally:
        reopened.close()
