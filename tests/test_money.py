from decimal import Decimal
import pytest
from horizonte.money import brl, cents, number
from horizonte.services.finance import amount, iso


@pytest.mark.parametrize('text,expected', [('1.250,50',125050), ('0,01',1), ('R$ 50,00',5000), ('1250',125000), ('-123,45',-12345)])
def test_money_exact(text, expected):
    assert cents(text, signed=True) == expected
    assert cents(number(expected), signed=True) == expected


@pytest.mark.parametrize('text', ['0,001', '12.50', 'NaN', '1e3', '', '1.23,45', '-0,01', '1,234'])
def test_invalid_money(text):
    with pytest.raises(ValueError):
        cents(text)


def test_display():
    assert brl(125050) == 'R$ 1.250,50'
    assert brl(-1) == 'R$ -0,01'
    assert cents('0,10') + cents('0,20') == 30


@pytest.mark.parametrize('value', [1.0, Decimal('1'), True, 0, -1, 10**16])
def test_domain_rejects_non_integer_and_limits(value):
    with pytest.raises(ValueError):
        amount(value)


@pytest.mark.parametrize('value', ['2024-02-30','2023-02-29','01/01/2024','20240101'])
def test_invalid_iso(value):
    with pytest.raises(ValueError):
        iso(value)


def test_leap_date():
    assert iso('2024-02-29') == '2024-02-29'
