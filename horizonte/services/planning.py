"""Parecer determinístico por data/quinzena. Só usa os valores cadastrados."""
import calendar
from datetime import date
from horizonte.services.finance import iso


class PlanningService:
    def __init__(self, finance):
        self.finance = finance
        self.db = finance.db

    def until(self, cutoff, *, account_id=None):
        cutoff = iso(cutoff)
        from horizonte.services.recurrences import RecurrenceService
        RecurrenceService(self.db).generate_through(cutoff)
        pending = self.db.conn.execute("""SELECT e.*, a.name account_name, c.name category_name
            FROM entries e JOIN accounts a ON a.id=e.account_id JOIN categories c ON c.id=e.category_id
            WHERE e.deleted_at IS NULL AND e.status='pending' AND e.due_date<=?
            AND (? IS NULL OR e.account_id=?)
            ORDER BY e.due_date,e.kind,e.id""", (cutoff,account_id,account_id)).fetchall()
        income = sum(r['amount_cents'] for r in pending if r['kind'] == 'income')
        expense = sum(r['amount_cents'] for r in pending if r['kind'] == 'expense')
        balance = sum(r['balance'] for r in self.finance.balances(cutoff) if account_id is None or r['id']==account_id)
        today = date.today().isoformat()
        return dict(cutoff=cutoff, balance=balance, income=income, expense=expense,
                    due_on_day=sum(r['amount_cents'] for r in pending if r['kind']=='expense' and r['due_date']==cutoff),
                    projected=balance + income - expense,
                    overdue=sum(r['amount_cents'] for r in pending if r['kind'] == 'expense' and r['due_date'] < min(today, cutoff)),
                    rows=pending)

    def overview(self, cutoff, *, account_id=None, scope='date', linked=False, generate=True):
        """Orçamento da seleção; ligar quinzenas é uma escolha explícita.

        O saldo bancário é informativo. projected preserva o resultado completo,
        incluindo recebidos/pagos. pending_result usa somente a receber − a pagar.
        """
        cutoff=iso(cutoff)
        if scope not in ('15','30','total','date') or type(linked) is not bool:
            raise ValueError('Escolha Dia 15, Dia 30 ou Total e confira o vínculo das quinzenas.')
        year,month,day=map(int,cutoff.split('-'));last=calendar.monthrange(year,month)[1]
        if scope=='15':day=15
        elif scope in ('30','total'):day=last
        end=date(year,month,day).isoformat()
        own_first=1 if scope=='total' or day<=15 else 16
        carries=linked and own_first==16
        start=date(year,month,1 if carries else own_first).isoformat()
        from horizonte.services.recurrences import RecurrenceService
        if generate:RecurrenceService(self.db).generate_through(end)
        rows=self.finance.entries(start,end,basis='due',account_id=account_id)
        income_total=sum(r['amount_cents'] for r in rows if r['kind']=='income')
        expense_total=sum(r['amount_cents'] for r in rows if r['kind']=='expense')
        pending=sorted((r for r in rows if r['status']=='pending'),key=lambda r:(r['due_date'],r['kind'],r['id']))
        income=sum(r['amount_cents'] for r in pending if r['kind']=='income')
        expense=sum(r['amount_cents'] for r in pending if r['kind']=='expense')
        balance=sum(r['balance'] for r in self.finance.balances(end) if account_id is None or r['id']==account_id)
        today=date.today().isoformat()
        return dict(cutoff=end,start=start,scope=scope,linked=carries,balance=balance,
                    income=income,expense=expense,income_total=income_total,expense_total=expense_total,
                    projected=income_total-expense_total,pending_result=income-expense,
                    income_paid=income_total-income,expense_paid=expense_total-expense,
                    due_on_day=sum(r['amount_cents'] for r in pending if r['kind']=='expense' and r['due_date']==end),
                    overdue=sum(r['amount_cents'] for r in pending if r['kind']=='expense' and r['due_date']<min(today,end)),
                    rows=pending,all_rows=sorted(rows,key=lambda r:(r['due_date'],r['kind'],r['id'])))

    def fortnights(self, year, month, *, account_id=None):
        last = calendar.monthrange(year, month)[1]
        from horizonte.services.recurrences import RecurrenceService
        RecurrenceService(self.db).generate_through(date(year,month,last).isoformat())
        result = []
        for first, end in ((1, 15), (16, last)):
            start, finish = date(year, month, first).isoformat(), date(year, month, end).isoformat()
            rows = self.finance.entries(start, finish, basis='due',account_id=account_id)
            totals = {kind: sum(r['amount_cents'] for r in rows if r['kind'] == kind) for kind in ('income', 'expense')}
            pending = {kind: sum(r['amount_cents'] for r in rows if r['kind'] == kind and r['status'] == 'pending') for kind in ('income', 'expense')}
            result.append(dict(start=start, end=finish, income=totals['income'], expense=totals['expense'],
                               remaining=totals['income'] - totals['expense'],
                               pending_income=pending['income'], pending_expense=pending['expense'],
                               projection=self.until(finish,account_id=account_id)['projected']))
        return result
