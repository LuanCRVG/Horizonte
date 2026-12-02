"""Divisão orientativa da sobra já calculada pelo planejamento do Horizonte."""
DEFAULT_RESERVE_BPS = 6000
PERCENT_KEY = 'surplus_reserve_bps'


def allocation(available, reserve_bps=DEFAULT_RESERVE_BPS):
    """Arredonda guardar/investir; o uso livre recebe o complemento exato."""
    if type(available) is not int or type(reserve_bps) is not int or not 0 <= reserve_bps <= 10000:
        raise ValueError('Use percentuais de 0% a 100%, com até duas casas decimais.')
    total = max(0, available)
    reserve = (total * reserve_bps + 5000) // 10000
    return dict(available=available, reserve_bps=reserve_bps, fun_bps=10000-reserve_bps,
                reserve=reserve, fun=total-reserve, deficit=max(0, -available),
                status='positive' if available > 0 else 'zero' if available == 0 else 'negative')


class SurplusService:
    def __init__(self, db):
        self.db = db

    def percent(self):
        try:
            value = int(self.db.get_setting(PERCENT_KEY, str(DEFAULT_RESERVE_BPS)))
            if not 0 <= value <= 10000:
                raise ValueError
            return value
        except ValueError:
            return DEFAULT_RESERVE_BPS

    def save_percent(self, reserve_bps):
        allocation(0, reserve_bps)
        self.db.set_setting(PERCENT_KEY, reserve_bps)

    def suggest(self, available):
        # Recebe a sobra da seleção existente; não consulta nem altera movimentos.
        return allocation(available, self.percent())
