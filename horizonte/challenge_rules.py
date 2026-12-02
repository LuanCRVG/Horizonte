"""Cálculo puro do cronograma. Datas reais e dinheiro planejado são separados."""
import calendar
from dataclasses import dataclass
from datetime import date
from horizonte.money import MAX_CENTS
from horizonte.services.finance import amount, iso


def month_add(start, offset):
    start = date.fromisoformat(iso(start))
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    if not 1900 <= year <= 9999:
        raise ValueError('O cronograma deve ficar entre os anos 1900 e 9999.')
    return date(year, month + 1, 1).isoformat()


@dataclass(frozen=True)
class Plan:
    start: str
    months: int
    mode: str = 'progressive'
    first: int = 5000
    increment: int = 5000
    target: int = 0
    due_day: int = 0  # Zero representa o último dia do mês.

    def schedule(self):
        start = iso(self.start)
        if not start.endswith('-01'):
            raise ValueError('O início deve ser o primeiro dia do mês de referência.')
        if type(self.months) is not int or not 1 <= self.months <= 600:
            raise ValueError('Escolha de 1 a 600 meses.')
        if type(self.due_day) is not int or not 0 <= self.due_day <= 31:
            raise ValueError('Vencimento inválido.')
        if self.mode not in ('fixed', 'progressive', 'target'):
            raise ValueError('Modalidade inválida.')
        if self.mode == 'target':
            amount(self.target)
            if self.target < self.months:
                raise ValueError('A meta precisa permitir pelo menos R$ 0,01 por mês.')
            base, rest = divmod(self.target, self.months)
            values = [base] * self.months
            values[-1] += rest
        else:
            amount(self.first)
            if type(self.increment) is not int or not 0 <= self.increment <= MAX_CENTS:
                raise ValueError('O incremento deve ser um valor positivo ou zero em centavos.')
            values = [self.first + (i * self.increment if self.mode == 'progressive' else 0) for i in range(self.months)]
        cumulative, rows = 0, []
        for index, value in enumerate(values):
            amount(value)
            reference = month_add(start, index)
            y, m = map(int, reference[:7].split('-'))
            last = calendar.monthrange(y, m)[1]
            due = date(y, m, min(self.due_day or last, last)).isoformat()
            cumulative += value
            if cumulative > MAX_CENTS:
                raise ValueError('O total do desafio ultrapassa o limite monetário permitido.')
            rows.append(dict(reference=reference, due=due, planned=value, accumulated=cumulative))
        return rows
