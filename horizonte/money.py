"""Conversão nas bordas do sistema. O domínio trabalha só com inteiros."""
import re
from decimal import Decimal, InvalidOperation

MAX_CENTS = 99_999_999_999_999


def cents(text: str, *, signed: bool = False) -> int:
    value = text.strip().removeprefix("R$").strip()
    # Aceita 1250,50 e 1.250,50; ponto sozinho não significa decimal.
    if not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?", value):
        raise ValueError("Informe um valor como 1.250,50, com até dois centavos.")
    try:
        result = int(Decimal(value.replace(".", "").replace(",", ".")) * 100)
    except (InvalidOperation, ValueError):
        raise ValueError("Valor monetário inválido.") from None
    if abs(result) > MAX_CENTS or (result < 0 and not signed):
        raise ValueError("Valor fora do intervalo permitido.")
    return result


def number(value: int) -> str:
    sign = "-" if value < 0 else ""
    whole, fraction = divmod(abs(value), 100)
    return f"{sign}{whole:,}".replace(",", ".") + f",{fraction:02d}"


def brl(value: int) -> str:
    return f"R$ {number(value)}"

