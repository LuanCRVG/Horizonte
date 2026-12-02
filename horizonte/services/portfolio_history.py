"""Fotografias locais do patrimônio: referências observadas, sem retroprojeção."""
from datetime import date
from horizonte.investments import CLASSES
from horizonte.money import MAX_CENTS


class PortfolioHistory:
    def __init__(self,db):self.db=db

    def capture(self,portfolio,observed_on=None):
        day=observed_on or date.today().isoformat()
        if date.fromisoformat(day).isoformat()!=day or day>date.today().isoformat():raise ValueError('Data de observação inválida.')
        if not portfolio['rows']:return
        with self.db.transaction() as con:
            for category in CLASSES:
                rows=[r for r in portfolio['rows'] if r['asset_class']==category]
                value=None if any(r['owned'] and r['value'] is None for r in rows) else sum(r['value'] or 0 for r in rows)
                cost=None if any(r['owned'] and r['cost'] is None for r in rows) else sum(r['cost'] or 0 for r in rows)
                con.execute('''INSERT INTO investment_snapshots(observed_on,asset_class,value_cents,cost_cents) VALUES (?,?,?,?)
                    ON CONFLICT(observed_on,asset_class) DO UPDATE SET value_cents=excluded.value_cents,cost_cents=excluded.cost_cents
                    WHERE value_cents IS NOT excluded.value_cents OR cost_cents IS NOT excluded.cost_cents''',(day,category,value,cost))

    def months(self,count=12,asset_class=None):
        if count not in (3,6,12,24) or (asset_class is not None and asset_class not in CLASSES):raise ValueError('Filtro de evolução inválido.')
        today=date.today();index=today.year*12+today.month-1-count+1;start=date(index//12,index%12+1,1).isoformat()
        rows=[dict(r) for r in self.db.conn.execute('''SELECT s.* FROM investment_snapshots s JOIN
            (SELECT substr(observed_on,1,7) month,max(observed_on) day FROM investment_snapshots WHERE observed_on>=? GROUP BY month) last
            ON s.observed_on=last.day WHERE (? IS NULL OR asset_class=?) ORDER BY s.observed_on,s.asset_class''',(start,asset_class,asset_class))]
        groups={}
        for row in rows:groups.setdefault(row['observed_on'],[]).append(row)
        result=[]
        for day,group in groups.items():
            complete=len(group)==(1 if asset_class else len(CLASSES))
            value=sum(r['value_cents'] for r in group) if complete and all(r['value_cents'] is not None for r in group) else None
            cost=sum(r['cost_cents'] for r in group) if complete and all(r['cost_cents'] is not None for r in group) else None
            result.append(dict(day=day,month=day[:7],value=value,cost=cost,gain=value-cost if value is not None and cost is not None else None))
        return result


def validate_snapshots(con):
    for day,category,value,cost in con.execute('SELECT observed_on,asset_class,value_cents,cost_cents FROM investment_snapshots'):
        try:
            if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:raise ValueError()
        except (ValueError,TypeError):raise ValueError('Data de patrimônio inválida no backup.') from None
        if category not in CLASSES or any(v is not None and (type(v) is not int or not 0<=v<=MAX_CENTS) for v in (value,cost)):
            raise ValueError('Valor histórico de patrimônio inválido no backup.')
