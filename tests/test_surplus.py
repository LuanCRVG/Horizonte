"""Sugestão da sobra existente: não vira desafio nem movimentação financeira."""
import json
from pathlib import Path
import pytest
from horizonte.services.planning import PlanningService
from horizonte.services.surplus import SurplusService, allocation, PERCENT_KEY

CASES = json.loads((Path(__file__).parent/'fixtures/surplus.json').read_text())


@pytest.mark.parametrize('case', CASES)
def test_allocation_examples_and_exact_cents(case):
    result = allocation(case['available'], case['reserve_bps'])
    assert (result['reserve'], result['fun']) == (case['reserve'], case['fun'])
    assert result['reserve'] + result['fun'] == max(0, case['available'])
    assert result['reserve_bps'] + result['fun_bps'] == 10000
    assert result['deficit'] == max(0, -case['available'])


@pytest.mark.parametrize('percent', [-1, 10001, 60.5, True, '6000'])
def test_invalid_percent_is_rejected(percent):
    with pytest.raises(ValueError):
        allocation(100, percent)


def test_preference_persists_without_creating_financial_data(db):
    service = SurplusService(db)
    assert service.percent() == 6000
    service.save_percent(7250)
    assert SurplusService(db).percent() == 7250
    assert service.suggest(10000)['fun'] == 2750
    for table in ('entries', 'transfers', 'challenges', 'installments', 'deposits'):
        assert db.conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0
    db.set_setting(PERCENT_KEY, 'corrompido')
    assert service.percent() == 6000
    db.set_setting(PERCENT_KEY, '10001')
    assert service.percent() == 6000


def test_uses_selected_fortnight_and_paid_is_not_counted_twice(finance, entry):
    f, account, _, income, _ = finance
    entry(kind='income', category_id=income, value=200000, due='2024-01-15', status='pending', paid=None)
    entry(kind='income', category_id=income, value=250000, due='2024-01-30', status='pending', paid=None)
    bill = entry(value=50000, due='2024-01-15', status='pending', paid=None)
    entry(value=100000, due='2024-01-30')
    planner, service = PlanningService(f), SurplusService(f.db)
    def suggest(scope, linked=False):
        return service.suggest(planner.overview('2024-01-31', scope=scope, linked=linked)['projected'])
    assert suggest('15')['reserve'] == 90000
    assert suggest('30')['reserve'] == 90000
    assert suggest('total')['reserve'] == 180000
    assert suggest('30', True)['reserve'] == 180000
    f.settle_entry(bill, 50000, '2024-01-16', expected_revision=f.entry(bill)['revision'])
    assert suggest('15')['reserve'] == 90000
    assert suggest('total')['reserve'] == 180000
    assert f.db.conn.execute('SELECT count(*) FROM entries').fetchone()[0] == 4


def test_large_integer_has_no_float_rounding():
    value = 99999999999999
    for percent in (1, 3333, 5000, 6000, 9999):
        result = allocation(value, percent)
        assert result['reserve'] == (value*percent+5000)//10000
        assert result['reserve'] + result['fun'] == value
