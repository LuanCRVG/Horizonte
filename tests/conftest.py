import pytest
from horizonte.db import Database
from horizonte.services.finance import FinanceService


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / 'data' / 'horizonte.sqlite3')
    yield database
    database.close()


@pytest.fixture
def finance(db):
    service = FinanceService(db)
    a = service.save_account('Corrente', 'Corrente', 100000, '2024-01-01')
    b = service.save_account('Reserva', 'Poupança', 20000, '2024-01-01')
    income = service.save_category('Salário', 'income')
    expense = service.save_category('Casa', 'expense')
    return service, a, b, income, expense


@pytest.fixture
def entry(finance):
    service, a, b, income, expense = finance

    def create(**changes):
        import uuid
        values = dict(description='Mercado', kind='expense', value=10000,
                      account_id=a, category_id=expense, due='2024-01-10',
                      status='paid', paid='2024-01-10', request_key=uuid.uuid4().hex)
        values.update(changes)
        return service.save_entry(**values)
    return create
