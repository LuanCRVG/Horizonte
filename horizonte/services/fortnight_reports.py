"""Fotografia do planejamento por vencimento, com totais e saldos reconciliados."""
from dataclasses import dataclass
from datetime import date,datetime
from horizonte.services.finance import FinanceService
from horizonte.services.planning import PlanningService
from horizonte.services.recurrences import month


@dataclass(frozen=True)
class FortnightSection:
    number: int
    start: str
    end: str
    rows: tuple
    carried: tuple
    totals: dict
    balance: int
    carried_income: int
    carried_expense: int
    projected: int


@dataclass(frozen=True)
class FortnightSnapshot:
    reference: str
    account_id: int | None
    account_name: str
    selected: int
    sections: tuple
    rows: tuple
    carried: tuple
    totals: dict
    generated_at: str

    @property
    def cumulative(self):
        return self.selected==0

    @property
    def result(self):
        return self.totals['projected'] if self.cumulative else self.totals['remaining']

    @property
    def payable(self):
        return self.totals['payable_until_end'] if self.cumulative else self.totals['expense_pending']

    @property
    def receivable(self):
        return self.totals['receivable_until_end'] if self.cumulative else self.totals['income_pending']

    @property
    def pending_result(self):
        return self.receivable-self.payable

    @property
    def pending_result_label(self):
        return 'Falta nas pendências' if self.pending_result<0 else 'Sobra após as pendências'

    @property
    def scope(self):
        return 'Total acumulado · mês completo' if self.cumulative else f'{self.selected}ª quinzena · saldo separado'

    @property
    def result_label(self):
        if self.cumulative:
            return 'Falta acumulada prevista' if self.result<0 else 'Saldo acumulado previsto'
        return f'Resultado completo da {self.selected}ª quinzena'

    @property
    def explanation(self):
        if self.cumulative:
            return 'Total acumulado: saldo realizado + receitas pendentes − contas pendentes até o fim do mês, incluindo pendências anteriores. Os saldos acumulados das quinzenas não devem ser somados.'
        return f'{self.selected}ª quinzena separada: o destaque mostra apenas a receber − a pagar. O resultado completo considera todas as receitas e despesas, incluindo recebidos e pagos. Ambos usam somente esta quinzena, sem saldo bancário ou valores da outra quinzena.'


def row_totals(rows):
    result={kind+'_'+status:sum(r['amount_cents'] for r in rows if r['kind']==kind and r['status']==status)
            for kind in ('income','expense') for status in ('pending','paid')}
    result['income_total']=result['income_pending']+result['income_paid']
    result['expense_total']=result['expense_pending']+result['expense_paid']
    result['remaining']=result['income_total']-result['expense_total']
    return result


class FortnightReportService:
    def __init__(self,db):
        self.db,self.finance=db,FinanceService(db)

    def build(self,reference,*,account_id=None,selected=0):
        reference=month(reference)
        if type(selected) is not int or selected not in (0,1,2):
            raise ValueError('Escolha as duas quinzenas, a primeira ou a segunda.')
        year,calendar_month=map(int,reference[:7].split('-'))
        with self.db.transaction():
            account_name=self.finance._get(self.db.conn,'accounts',account_id)['name'] if account_id else 'Todas as contas'
            planning=PlanningService(self.finance)
            periods=planning.fortnights(year,calendar_month,account_id=account_id)
            sections=[]
            for number,period in enumerate(periods,1):
                if selected and selected!=number:continue
                rows=tuple(dict(r) for r in self.finance.entries(period['start'],period['end'],account_id=account_id,basis='due'))
                rows=tuple(sorted(rows,key=lambda r:(r['due_date'],r['kind'],r['id'])))
                position=planning.until(period['end'],account_id=account_id)
                carried=tuple(dict(r) for r in position['rows'] if r['due_date']<period['start'])
                totals=row_totals(rows)
                carry=row_totals(carried)
                projected=position['balance']+carry['income_pending']-carry['expense_pending']+totals['income_pending']-totals['expense_pending']
                assert projected==position['projected']
                sections.append(FortnightSection(number,period['start'],period['end'],rows,carried,totals,position['balance'],carry['income_pending'],carry['expense_pending'],projected))
            rows=tuple(r for section in sections for r in section.rows)
            # Carregados antes do início da seleção entram uma única vez no total.
            carried=sections[0].carried
            totals=row_totals(rows);carry=row_totals(carried)
            totals.update(carried_income=carry['income_pending'],carried_expense=carry['expense_pending'],
                payable_until_end=totals['expense_pending']+carry['expense_pending'],
                receivable_until_end=totals['income_pending']+carry['income_pending'],
                projected=sections[-1].projected,balance=sections[-1].balance)
            return FortnightSnapshot(reference,account_id,account_name,selected,tuple(sections),rows,carried,totals,datetime.now().isoformat(timespec='seconds'))
