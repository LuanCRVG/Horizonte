import calendar
from datetime import date
from horizonte.services.finance import amount,FinanceService
from horizonte.services.recurrences import month


class BudgetService:
    def __init__(self,db):
        self.db=db

    def save(self,reference,category_id,value):
        reference=month(reference)
        amount(value)
        with self.db.transaction() as con:
            category=FinanceService._get(con,'categories',category_id)
            previous=con.execute('SELECT id FROM budgets WHERE month=? AND category_id=?',(reference,category_id)).fetchone()
            if category['kind']!='expense' or (category['archived'] and not previous):
                raise ValueError('Escolha uma categoria de despesa ativa.')
            con.execute('INSERT INTO budgets(month,category_id,limit_cents) VALUES (?,?,?) ON CONFLICT(month,category_id) DO UPDATE SET limit_cents=excluded.limit_cents',(reference,category_id,value))

    def remove(self,reference,category_id):
        with self.db.transaction() as con:
            con.execute('DELETE FROM budgets WHERE month=? AND category_id=?',(month(reference),category_id))

    def list(self,reference):
        reference=month(reference)
        y,m=int(reference[:4]),int(reference[5:7])
        end=date(y,m,calendar.monthrange(y,m)[1]).isoformat()
        records=self.db.conn.execute('''SELECT b.*,c.name,c.archived,
            COALESCE((SELECT SUM(amount_cents) FROM entries e WHERE e.deleted_at IS NULL AND e.kind='expense' AND e.status='paid' AND e.category_id=b.category_id AND e.paid_date BETWEEN ? AND ?),0) actual,
            COALESCE((SELECT SUM(amount_cents) FROM entries e WHERE e.deleted_at IS NULL AND e.kind='expense' AND e.status='pending' AND e.category_id=b.category_id AND e.due_date BETWEEN ? AND ?),0) pending
            FROM budgets b JOIN categories c ON c.id=b.category_id WHERE b.month=? ORDER BY c.name''',(reference,end,reference,end,reference)).fetchall()
        return [dict(r,remaining=r['limit_cents']-r['actual'],after_pending=r['limit_cents']-r['actual']-r['pending']) for r in records]
