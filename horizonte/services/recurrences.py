"""Recorrências mensais versionadas, com uma ocorrência por série/mês."""
import calendar
from dataclasses import dataclass,asdict
from datetime import date,datetime
from hashlib import sha256

from horizonte.challenge_rules import month_add
from horizonte.services.finance import FinanceService,amount,iso,name


def month(value):
    return iso(value)[:7]+'-01'


def months(start,end):
    start,end = month(start),month(end)
    count=(int(end[:4])-int(start[:4]))*12+int(end[5:7])-int(start[5:7])+1
    if count>1200:
        raise ValueError('A operação excede 100 anos de ocorrências. Escolha um período mais próximo.')
    return [month_add(start,i) for i in range(max(0,count))]


def due_date(reference,day):
    reference=month(reference)
    y,m=int(reference[:4]),int(reference[5:7])
    last=calendar.monthrange(y,m)[1]
    return date(y,m,min(day or last,last)).isoformat()


def installment_values(value, count, basis):
    amount(value)
    if type(count) is not int or not 2 <= count <= 600 or basis not in ('total', 'each'):
        raise ValueError('Escolha de 2 a 600 parcelas e informe se o valor é total ou por parcela.')
    total = value if basis == 'total' else value * count
    amount(total)
    base, remainder = divmod(total, count)
    if base < 1:
        raise ValueError('O total deve permitir pelo menos R$ 0,01 em cada parcela.')
    return total, base, base + remainder


@dataclass(frozen=True)
class RuleValues:
    description: str
    kind: str
    value: int
    account_id: int
    category_id: int
    day: int
    notes: str=''

    @classmethod
    def from_row(cls,row):
        return cls(row['description'],row['kind'],row['amount_cents'],row['account_id'],row['category_id'],row['due_day'],row['notes'])


class RecurrenceService:
    def __init__(self,db):
        self.db,self.finance=db,FinanceService(db)

    def _validate(self,values,end=None,start=None):
        amount(values.value)
        name(values.description,160)
        if values.kind not in ('income','expense') or type(values.day) is not int or not 0<=values.day<=31 or len(values.notes)>4000:
            raise ValueError('Confira o tipo, vencimento e observações da recorrência.')
        account=self.finance._get(self.db.conn,'accounts',values.account_id)
        category=self.finance._get(self.db.conn,'categories',values.category_id)
        if account['archived'] or category['archived'] or category['kind']!=values.kind:
            raise ValueError('A recorrência exige conta e categoria ativas, do tipo correto.')
        if end and (month(end)!=end or (start and end<start)):
            raise ValueError('O último mês deve ser igual ou posterior ao primeiro mês.')

    def get(self,ident,con=None):
        row=(con or self.db.conn).execute('SELECT * FROM recurring_series WHERE id=?',(ident,)).fetchone()
        if row is None:
            raise ValueError('Recorrência não encontrada.')
        return row

    def latest_rule(self,ident):
        self.get(ident)
        return self.db.conn.execute('SELECT * FROM recurring_rules WHERE series_id=? ORDER BY superseded,start_month DESC,id DESC LIMIT 1',(ident,)).fetchone()

    def all(self):
        result=[]
        today=month(date.today().isoformat())
        for series in self.db.conn.execute('SELECT * FROM recurring_series ORDER BY id DESC'):
            rule=self.latest_rule(series['id'])
            active=self.db.conn.execute('SELECT 1 FROM recurring_rules WHERE series_id=? AND superseded=0 AND (end_month IS NULL OR end_month>=?)',(series['id'],today)).fetchone()
            result.append(dict(series,description=rule['description'],kind=rule['kind'],value=rule['amount_cents'],day=rule['due_day'],start=rule['start_month'],end=rule['end_month'],active=bool(active)))
        return result

    @staticmethod
    def _insert_rule(con,series,start,end,values):
        return con.execute('''INSERT INTO recurring_rules(series_id,start_month,end_month,description,kind,amount_cents,account_id,category_id,due_day,notes)
            VALUES (?,?,?,?,?,?,?,?,?,?)''',(series,start,end,values.description.strip(),values.kind,values.value,values.account_id,values.category_id,values.day,values.notes)).lastrowid

    def create(self,entry_values,day,request_key,*,end_month=None):
        """Salva a primeira ocorrência e a regra na mesma transação."""
        start=month(entry_values['due'])
        values=RuleValues(entry_values['description'],entry_values['kind'],entry_values['value'],entry_values['account_id'],entry_values['category_id'],day,entry_values.get('notes',''))
        self._validate(values,end_month,start)
        if due_date(start,day)!=entry_values['due']:
            raise ValueError('Confira o dia da repetição e o primeiro vencimento; eles devem corresponder.')
        with self.db.transaction() as con:
            duplicate=con.execute('SELECT id FROM recurring_series WHERE request_key=?',(request_key,)).fetchone()
            if duplicate:
                return duplicate[0]
            if entry_values.get('entry_id'):
                old=self.finance._get(con,'entries',entry_values['entry_id'])
                if old['series_id']:
                    raise ValueError('Este lançamento já pertence a uma recorrência.')
            historical=bool(entry_values.get('entry_id')) and start<month(date.today().isoformat())
            future_start=month_add(month(date.today().isoformat()),1) if historical else start
            if historical and end_month and end_month<future_start:
                raise ValueError('Para repetir um registro antigo, escolha Sem mês final ou uma duração que alcance o próximo mês. O histórico anterior não será recriado.')
            series=con.execute('INSERT INTO recurring_series(request_key) VALUES (?)',(request_key,)).lastrowid
            rule=self._insert_rule(con,series,start,start if historical else end_month,values)
            if historical:
                self._insert_rule(con,series,future_start,end_month,values)
                con.execute('UPDATE recurring_series SET generated_through=? WHERE id=?',(month(date.today().isoformat()),series))
            entry_id=self.finance.save_entry(**entry_values)
            con.execute('UPDATE entries SET series_id=?,occurrence_month=?,rule_id=? WHERE id=?',(series,start,rule,entry_id))
            target=max(start,month_add(month(date.today().isoformat()),12))
            self._generate(con,series,target)
            con.execute("INSERT INTO recurrence_changes(series_id,request_key,from_month,new_rule_id,action,changed_count,preserved_count) VALUES (?,?,?,?,'created',1,0)",(series,request_key,start,rule))
            return series

    def create_installments(self, entry_values, count, basis, request_key):
        total, base, last = installment_values(entry_values['value'], count, basis)
        description = name(entry_values['description'], 150)
        start = month(entry_values['due'])
        end = month_add(start, count - 1)
        day = int(iso(entry_values['due'])[-2:])
        values = RuleValues(description, entry_values['kind'], base, entry_values['account_id'], entry_values['category_id'], day, entry_values.get('notes', ''))
        self._validate(values, end, start)
        with self.db.transaction() as con:
            duplicate = con.execute('SELECT id FROM recurring_series WHERE request_key=?', (request_key,)).fetchone()
            if duplicate:
                return duplicate[0]
            if entry_values.get('entry_id') and self.finance._get(con, 'entries', entry_values['entry_id'])['series_id']:
                raise ValueError('Este lançamento já pertence a uma repetição.')
            series = con.execute("INSERT INTO recurring_series(request_key,mode,installment_count,installment_total_cents) VALUES (?,'installments',?,?)", (request_key, count, total)).lastrowid
            rule = self._insert_rule(con, series, start, end, values)
            first = dict(entry_values, value=base, description=f'{description} (1/{count})')
            entry_id = self.finance.save_entry(**first)
            con.execute('UPDATE entries SET series_id=?,occurrence_month=?,rule_id=?,installment_number=1 WHERE id=?', (series, start, rule, entry_id))
            self._generate(con, series, end)
            con.execute("INSERT INTO recurrence_changes(series_id,request_key,from_month,new_rule_id,action,changed_count,preserved_count) VALUES (?,?,?,?,'installments-created',?,0)", (series, request_key, start, rule, count))
            return series

    def _generate(self,con,series_id,through):
        series=self.get(series_id,con)
        rules=con.execute('SELECT * FROM recurring_rules WHERE series_id=? AND superseded=0 ORDER BY start_month',(series_id,)).fetchall()
        if not rules:
            return 0
        through=min(month(through),max(r['end_month'] or month(through) for r in rules))
        if series['generated_through'] and through<=series['generated_through']:
            return 0
        start=month_add(series['generated_through'],1) if series['generated_through'] else min(r['start_month'] for r in rules)
        if start>through:
            return 0
        created=0
        for reference in months(start,through):
            rule=next((r for r in rules if r['start_month']<=reference and (r['end_month'] is None or r['end_month']>=reference)),None)
            if rule is None or con.execute('SELECT 1 FROM entries WHERE series_id=? AND occurrence_month=?',(series_id,reference)).fetchone():
                continue
            description, value, number = rule['description'], rule['amount_cents'], None
            if series['mode'] == 'installments':
                origin = con.execute('SELECT MIN(start_month) FROM recurring_rules WHERE series_id=?', (series_id,)).fetchone()[0]
                number = (int(reference[:4])-int(origin[:4]))*12+int(reference[5:7])-int(origin[5:7])+1
                if not 1 <= number <= series['installment_count']:
                    continue
                total, base, last = installment_values(series['installment_total_cents'], series['installment_count'], 'total')
                value = last if number == series['installment_count'] else base
                description = f"{description} ({number}/{series['installment_count']})"
            ident=self.finance.save_entry(description=description,kind=rule['kind'],value=value,account_id=rule['account_id'],category_id=rule['category_id'],due=due_date(reference,rule['due_day']),status='pending',paid=None,notes=rule['notes'],request_key=f'recurrence:{series_id}:{reference}')
            con.execute('UPDATE entries SET series_id=?,occurrence_month=?,rule_id=?,installment_number=? WHERE id=?',(series_id,reference,rule['id'],number,ident))
            created+=1
        con.execute('UPDATE recurring_series SET generated_through=? WHERE id=?',(through,series_id))
        return created

    def generate_through(self,through):
        through=month(through)
        with self.db.transaction() as con:
            return sum(self._generate(con,r['id'],through) for r in con.execute('SELECT id FROM recurring_series').fetchall())

    def preview(self,ident,from_month,values=None,*,end_month=None,stop=False):
        series=self.get(ident)
        if series['mode'] == 'installments' and not stop:
            raise ValueError('Para parcelas, edite o lançamento em Pagar e receber. O vencimento pode ser aplicado às próximas; valores são ajustados por parcela.')
        start=month(from_month)
        if start<month(date.today().isoformat()):
            raise ValueError('A edição de futuras começa no mês atual ou num mês futuro.')
        if not stop:
            if values is None:
                raise ValueError('Informe os dados da nova regra.')
            self._validate(values,end_month,start)
        horizon=max(series['generated_through'] or start,start)
        existing={r['occurrence_month']:r for r in self.db.conn.execute('SELECT * FROM entries WHERE series_id=? AND occurrence_month>=?',(ident,start))}
        rows=[]
        for reference in months(start,horizon):
            old=existing.get(reference)
            protected=old is not None and (old['status']=='paid' or old['is_exception'] or (old['deleted_at'] and not old['recurrence_cancelled']) or old['due_date']<date.today().isoformat())
            covered=not stop and (end_month is None or reference<=end_month)
            if protected:
                action='preserve'
            elif not covered:
                action='cancel' if old and not old['deleted_at'] else 'none'
            elif old is None:
                action='create'
            else:
                action='update'
            new_due=due_date(reference,values.day) if covered else None
            if action=='create' and new_due<date.today().isoformat():
                action='none'  # Não inventa uma obrigação passada ao editar o futuro.
            rows.append(dict(reference=reference,entry_id=old['id'] if old else None,old_cents=old['amount_cents'] if old else None,new_cents=values.value if covered and action!='preserve' else old['amount_cents'] if old else None,due=old['due_date'] if protected else new_due,action=action,old_revision=old['revision'] if old else None))
        token=sha256(repr((series['revision'],start,end_month,stop,asdict(values) if values else None,rows)).encode()).hexdigest()
        return dict(rows=rows,token=token,revision=series['revision'],through=horizon,changed=sum(r['action'] in ('create','update','cancel') for r in rows),preserved=sum(r['action']=='preserve' for r in rows))

    def change_future(self,ident,from_month,values,request_key,*,preview_token,end_month=None,stop=False):
        with self.db.transaction() as con:
            duplicate=con.execute('SELECT series_id FROM recurrence_changes WHERE request_key=?',(request_key,)).fetchone()
            if duplicate:
                return duplicate[0]
            preview=self.preview(ident,from_month,values,end_month=end_month,stop=stop)
            if preview['token']!=preview_token:
                raise ValueError('A recorrência ou suas ocorrências mudaram. Gere uma nova prévia.')
            start=month(from_month)
            for old in con.execute('SELECT * FROM recurring_rules WHERE series_id=? AND superseded=0',(ident,)).fetchall():
                if old['start_month']>=start:
                    con.execute('UPDATE recurring_rules SET superseded=1 WHERE id=?',(old['id'],))
                elif old['end_month'] is None or old['end_month']>=start:
                    con.execute('UPDATE recurring_rules SET end_month=? WHERE id=?',(month_add(start,-1),old['id']))
            rule=self._insert_rule(con,ident,start,end_month,values) if not stop else None
            for item in preview['rows']:
                action=item['action']
                if action=='cancel':
                    con.execute('UPDATE entries SET deleted_at=?,recurrence_cancelled=1,revision=revision+1 WHERE id=?',(datetime.now().isoformat(),item['entry_id']))
                elif action in ('create','update'):
                    if action=='create':
                        entry_id=self.finance.save_entry(description=values.description,kind=values.kind,value=values.value,account_id=values.account_id,category_id=values.category_id,due=item['due'],status='pending',paid=None,notes=values.notes,request_key=f"recurrence:{ident}:{item['reference']}")
                        con.execute('UPDATE entries SET series_id=?,occurrence_month=?,rule_id=? WHERE id=?',(ident,item['reference'],rule,entry_id))
                    else:
                        con.execute('''UPDATE entries SET description=?,kind=?,amount_cents=?,account_id=?,category_id=?,due_date=?,notes=?,rule_id=?,deleted_at=NULL,recurrence_cancelled=0,revision=revision+1 WHERE id=?''',
                            (values.description.strip(),values.kind,values.value,values.account_id,values.category_id,item['due'],values.notes,rule,item['entry_id']))
            con.execute('UPDATE recurring_series SET revision=revision+1,generated_through=? WHERE id=?',(preview['through'],ident))
            con.execute('INSERT INTO recurrence_changes(series_id,request_key,from_month,new_rule_id,action,changed_count,preserved_count) VALUES (?,?,?,?,?,?,?)',(ident,request_key,start,rule,'stopped' if stop else 'changed',preview['changed'],preview['preserved']))
            return ident
