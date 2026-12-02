"""Relatório imutável das linhas filtradas; exportadores usam a mesma fotografia."""
import calendar
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from collections import defaultdict
from horizonte.services.finance import FinanceService,iso
from horizonte.services.recurrences import RecurrenceService,month,month_add


@dataclass(frozen=True)
class ReportFilters:
    start: str
    end: str
    account_id: int | None=None
    category_id: int | None=None
    status: str | None=None
    basis: str='movement'
    query: str=''
    kind: str | None=None
    receipts: str='all'


@dataclass(frozen=True)
class ReportSnapshot:
    filters: ReportFilters
    rows: tuple
    totals: dict
    monthly: tuple
    balances: tuple
    categories: tuple
    description: str
    generated_at: str


class ReportService:
    def __init__(self,db):
        self.db,self.finance=db,FinanceService(db)

    def build(self,filters):
        iso(filters.start);iso(filters.end)
        if filters.start>filters.end or filters.basis not in ('movement','due') or filters.status not in (None,'pending','paid'):
            raise ValueError('Confira o período e os filtros do relatório.')
        if filters.kind not in (None,'income','expense') or filters.receipts not in ('all','with','without'):
            raise ValueError('Confira os filtros de pagamentos e comprovantes.')
        if filters.receipts!='all' and (filters.kind!='expense' or filters.status!='paid'):
            raise ValueError('O filtro de comprovantes é exclusivo de contas pagas.')
        RecurrenceService(self.db).generate_through(filters.end)
        rows=[dict(r) for r in self.finance.entries(filters.start,filters.end,account_id=filters.account_id,category_id=filters.category_id,status=filters.status,basis=filters.basis,query=filters.query,kind=filters.kind)]
        from horizonte.services.receipts import ReceiptService
        receipts=ReceiptService(self.db)
        for row in rows:
            row['receipts']=tuple(dict(r) for r in receipts.list(row['id'])) if row['kind']=='expense' and row['status']=='paid' else ()
        if filters.receipts!='all':rows=[r for r in rows if bool(r['receipts'])==(filters.receipts=='with')]
        def reference(row):
            return row['due_date'] if filters.basis=='due' else row['paid_date'] or row['due_date']
        rows.sort(key=lambda r:(reference(r),r['id']))
        totals={kind+'_'+status:sum(r['amount_cents'] for r in rows if r['kind']==kind and r['status']==status) for kind in ('income','expense') for status in ('paid','pending')}
        totals['result']=totals['income_paid']-totals['expense_paid']
        totals['planned_result']=totals['result']+totals['income_pending']-totals['expense_pending']
        buckets=defaultdict(lambda:dict(income_paid=0,expense_paid=0,income_pending=0,expense_pending=0))
        categories=defaultdict(int)
        for row in rows:
            buckets[reference(row)[:7]][row['kind']+'_'+row['status']]+=row['amount_cents']
            if row['kind']=='expense' and row['status']=='paid':
                categories[row['category_name']]+=row['amount_cents']
        end=month(filters.end)
        count=(int(end[:4])-int(filters.start[:4]))*12+int(end[5:7])-int(filters.start[5:7])+1
        references=[month_add(end,-offset) for offset in reversed(range(min(count,12)))]
        monthly=tuple(dict(reference=m[:7],**buckets[m[:7]]) for m in references)
        days=(date.fromisoformat(filters.end)-date.fromisoformat(filters.start)).days
        if days<=62:
            cutoffs=[(date.fromisoformat(filters.start)+timedelta(days=i)).isoformat() for i in range(days+1)]
        else:
            cutoffs=[min(date(int(m[:4]),int(m[5:7]),calendar.monthrange(int(m[:4]),int(m[5:7]))[1]).isoformat(),filters.end) for m in references]
        balances=[]
        for cutoff in cutoffs:
            value=sum(r['balance'] for r in self.finance.balances(cutoff) if filters.account_id is None or r['id']==filters.account_id)
            balances.append((cutoff,value))
        account=self.finance._get(self.db.conn,'accounts',filters.account_id)['name'] if filters.account_id else 'Todas as contas'
        category=self.finance._get(self.db.conn,'categories',filters.category_id)['name'] if filters.category_id else 'Todas as categorias'
        description=f"{account} | {category} | "+({'paid':'Realizados','pending':'Pendentes'}.get(filters.status,'Realizados e pendentes'))+' | '+('Vencimento' if filters.basis=='due' else 'Pagamento para realizados; vencimento para pendentes')
        payments=filters.kind=='expense' and filters.status=='paid'
        if payments:description=f"{account} | {category} | Títulos pagos | "+('Vencimento' if filters.basis=='due' else 'Data do pagamento')
        if filters.query:
            description+=' | Busca: '+filters.query
        if filters.kind and not payments:description+=' | '+('Contas a pagar' if filters.kind=='expense' else 'Recebimentos')
        if filters.kind=='expense' and filters.status=='paid':
            description+=' | '+{'all':'Com e sem foto','with':'Com foto de comprovante','without':'Sem foto de comprovante'}[filters.receipts]
        return ReportSnapshot(filters,tuple(rows),totals,monthly,tuple(balances),tuple(sorted(categories.items(),key=lambda r:r[1],reverse=True)),description,datetime.now().isoformat(timespec='seconds'))
