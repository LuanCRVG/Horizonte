"""Desafios, depósitos e vínculos atômicos com transferências próprias."""
from datetime import date, datetime
from hashlib import sha256

from horizonte.challenge_rules import Plan
from horizonte.money import MAX_CENTS
from horizonte.services.finance import FinanceService, amount, iso, name


def deposit_event(con, old, action, value, when, reason):
    con.execute('''INSERT INTO deposit_events(deposit_id,action,old_cents,new_cents,old_date,new_date,reason)
        VALUES (?,?,?,?,?,?,?)''', (old['id'],action,old['amount_cents'],value,old['actual_date'],when,reason))


def touch_challenge(con, installment_id):
    con.execute('UPDATE challenges SET revision=revision+1 WHERE id=(SELECT challenge_id FROM installments WHERE id=?)', (installment_id,))


def sync_transfer_deposit(con, transfer_id, *, value=None, when=None, void=False, reason):
    """Chamado dentro da mesma transação que altera a transferência."""
    dep = con.execute('SELECT * FROM deposits WHERE transfer_id=? AND voided_at IS NULL', (transfer_id,)).fetchone()
    if not dep:
        return
    if void:
        con.execute('UPDATE deposits SET voided_at=?,revision=revision+1 WHERE id=?', (datetime.now().isoformat(),dep['id']))
        deposit_event(con,dep,'voided',0,None,reason)
    else:
        con.execute('UPDATE deposits SET amount_cents=?,actual_date=?,revision=revision+1 WHERE id=?', (value,when,dep['id']))
        deposit_event(con,dep,'corrected',value,when,reason)
    touch_challenge(con,dep['installment_id'])


class ChallengeService:
    def __init__(self, db):
        self.db = db
        self.finance = FinanceService(db)

    def all(self):
        return self.db.conn.execute('SELECT * FROM challenges ORDER BY archived,name,id').fetchall()

    def get(self, ident, con=None):
        row = (con or self.db.conn).execute('SELECT * FROM challenges WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('Desafio não encontrado.')
        return row

    def _installment(self, ident, con=None):
        row = (con or self.db.conn).execute('''SELECT i.*,c.archived FROM installments i
            JOIN challenges c ON c.id=i.challenge_id WHERE i.id=?''',(ident,)).fetchone()
        if row is None or not row['active']:
            raise ValueError('Parcela não encontrada no cronograma atual.')
        return row

    def preview(self, plan: Plan, challenge_id=None, *, con=None):
        con = con or self.db.conn
        candidate = {r['reference']:r for r in plan.schedule()}
        rows, preserved = [], set()
        old_total = 0
        if challenge_id:
            self.get(challenge_id,con)
            if plan.start < date.today().replace(day=1).isoformat():
                raise ValueError('Para editar o futuro, escolha o mês atual ou um mês futuro.')
            existing = con.execute('''SELECT i.*,EXISTS(SELECT 1 FROM deposits d WHERE d.installment_id=i.id) has_history
                FROM installments i WHERE challenge_id=? AND active=1 ORDER BY reference_month''',(challenge_id,)).fetchall()
            for r in existing:
                old_total += r['planned_cents']
                protected = r['reference_month'] < plan.start or r['due_date'] <= date.today().isoformat() or r['has_history']
                if protected:
                    rows.append(dict(id=r['id'], reference=r['reference_month'], due=r['due_date'], planned=r['planned_cents'], preserved=True))
                    preserved.add(r['reference_month'])
        for r in candidate.values():
            if r['reference'] in preserved:
                continue
            if challenge_id and r['due'] <= date.today().isoformat():
                raise ValueError('O novo cronograma precisa de vencimentos futuros. Escolha o próximo mês ou um dia posterior.')
            rows.append(dict(id=None, reference=r['reference'],due=r['due'],planned=r['planned'],preserved=False))
        rows.sort(key=lambda r:r['reference'])
        accumulated = 0
        for row in rows:
            accumulated += row['planned']
            row['accumulated'] = accumulated
        if accumulated > MAX_CENTS:
            raise ValueError('O total do cronograma ultrapassa o limite permitido.')
        token = sha256(repr([(r['reference'],r['due'],r['planned'],r['preserved']) for r in rows]).encode()).hexdigest()
        return dict(rows=rows,total=accumulated,old_total=old_total,preserved=len(preserved),token=token)

    def save(self, label, description, plan, request_key, *, challenge_id=None, expected_revision=None, preview_token):
        label = name(label)
        if len(description)>4000 or not request_key:
            raise ValueError('Confira a descrição do desafio.')
        with self.db.transaction() as con:
            duplicate = con.execute('SELECT id FROM challenges WHERE request_key=?',(request_key,)).fetchone() if not challenge_id else con.execute('SELECT challenge_id FROM challenge_changes WHERE request_key=?',(request_key,)).fetchone()
            if duplicate:
                return duplicate[0]
            old = self.get(challenge_id,con) if challenge_id else None
            if old and old['revision'] != expected_revision:
                raise ValueError('O desafio recebeu alterações após a abertura do formulário. Reabra para gerar uma nova prévia.')
            preview = self.preview(plan,challenge_id,con=con)
            if preview['token'] != preview_token:
                raise ValueError('O cronograma mudou. Atualize a prévia antes de salvar.')
            fields = (label,description,plan.start,plan.months,plan.mode,plan.first,plan.increment,plan.target,plan.due_day)
            if not challenge_id:
                challenge_id = con.execute('''INSERT INTO challenges(name,description,start_month,duration,mode,first_cents,increment_cents,target_cents,due_day,request_key)
                    VALUES (?,?,?,?,?,?,?,?,?,?)''',(*fields,request_key)).lastrowid
            else:
                con.execute('''UPDATE challenges SET name=?,description=?,start_month=?,duration=?,mode=?,first_cents=?,increment_cents=?,target_cents=?,due_day=?,revision=revision+1 WHERE id=?''',(*fields,challenge_id))
            change_id = con.execute('INSERT INTO challenge_changes(challenge_id,request_key,old_total,new_total,description) VALUES (?,?,?,?,?)',
                (challenge_id,request_key,preview['old_total'],preview['total'],f"Cronograma confirmado; {preview['preserved']} parcela(s) preservada(s). Nome: {label}")).lastrowid
            existing = {r['reference_month']:r for r in con.execute('SELECT * FROM installments WHERE challenge_id=?',(challenge_id,))}
            active_months = set()
            for r in preview['rows']:
                active_months.add(r['reference'])
                previous = existing.get(r['reference'])
                if previous:
                    ident = previous['id']
                    if (previous['planned_cents'],previous['due_date'],previous['active']) == (r['planned'],r['due'],1):
                        continue
                    con.execute('UPDATE installments SET planned_cents=?,due_date=?,active=1 WHERE id=?',(r['planned'],r['due'],ident))
                else:
                    ident = con.execute('INSERT INTO installments(challenge_id,reference_month,due_date,planned_cents) VALUES (?,?,?,?)', (challenge_id,r['reference'],r['due'],r['planned'])).lastrowid
                self._schedule_event(con,change_id,ident,previous,r['planned'],r['due'],1)
            for previous in existing.values():
                if previous['active'] and previous['reference_month'] not in active_months:
                    con.execute('UPDATE installments SET active=0 WHERE id=?',(previous['id'],))
                    self._schedule_event(con,change_id,previous['id'],previous,None,None,0)
            return challenge_id

    @staticmethod
    def _schedule_event(con,change_id,ident,old,value,due,active):
        con.execute('''INSERT INTO schedule_changes(change_id,installment_id,old_cents,new_cents,old_due,new_due,old_active,new_active)
            VALUES (?,?,?,?,?,?,?,?)''',(change_id,ident,old['planned_cents'] if old else None,value,old['due_date'] if old else None,due,old['active'] if old else None,active))

    def archive(self, ident, archived=True):
        with self.db.transaction() as con:
            self.get(ident,con)
            con.execute('UPDATE challenges SET archived=?,revision=revision+1 WHERE id=?',(int(archived),ident))

    def schedule(self, ident, *, today=None):
        self.get(ident)
        today = iso(today or date.today().isoformat())
        records = self.db.conn.execute('''SELECT i.*,COALESCE((SELECT SUM(d.amount_cents) FROM deposits d
            WHERE d.installment_id=i.id AND d.voided_at IS NULL),0) actual_cents
            FROM installments i WHERE i.challenge_id=? AND i.active=1 ORDER BY i.reference_month''',(ident,)).fetchall()
        planned, actual, rows = 0,0,[]
        for r in records:
            planned += r['planned_cents']
            actual += r['actual_cents']
            state = 'Concluído' if r['actual_cents']>=r['planned_cents'] else ('Parcial' if r['actual_cents']>0 else 'Pendente')
            rows.append(dict(r,accumulated_planned=planned,accumulated_actual=actual,state=state,
                overdue=r['due_date']<today and r['actual_cents']<r['planned_cents'],
                remaining=max(0,r['planned_cents']-r['actual_cents']),excess=max(0,r['actual_cents']-r['planned_cents'])))
        return rows

    def totals(self, ident, *, today=None):
        rows = self.schedule(ident,today=today)
        planned = sum(r['planned_cents'] for r in rows)
        actual = sum(r['actual_cents'] for r in rows)
        return dict(planned=planned,actual=actual,remaining=max(0,planned-actual),excess=max(0,actual-planned),
            overdue=sum(r['remaining'] for r in rows if r['overdue']),completed=sum(r['state']=='Concluído' for r in rows),
            count=len(rows),percent=(actual*10000+planned//2)//planned if planned else 0)

    def deposits(self, installment_id):
        return self.db.conn.execute('''SELECT d.*,a.name source_name,b.name target_name FROM deposits d
            LEFT JOIN transfers t ON t.id=d.transfer_id LEFT JOIN accounts a ON a.id=t.source_id
            LEFT JOIN accounts b ON b.id=t.target_id WHERE d.installment_id=? ORDER BY d.actual_date,d.id''',(installment_id,)).fetchall()

    def history(self, deposit_id):
        return self.db.conn.execute('SELECT * FROM deposit_events WHERE deposit_id=? ORDER BY id',(deposit_id,)).fetchall()

    def available_transfers(self):
        return self.db.conn.execute('''SELECT t.*,a.name source_name,b.name target_name FROM transfers t
            JOIN accounts a ON a.id=t.source_id JOIN accounts b ON b.id=t.target_id
            WHERE t.voided_at IS NULL AND NOT EXISTS(SELECT 1 FROM deposits d WHERE d.transfer_id=t.id AND d.voided_at IS NULL)
            ORDER BY t.date DESC,t.id DESC''').fetchall()

    def add_deposit(self, installment_id,value,when,request_key,*,mode='progress',source=None,target=None,transfer_id=None,notes=''):
        amount(value)
        when = iso(when)
        if when>date.today().isoformat() or len(notes)>4000 or not request_key:
            raise ValueError('Informe uma data realizada até hoje e observações com até 4.000 caracteres.')
        if mode not in ('progress','new_transfer','existing_transfer'):
            raise ValueError('Forma de registro inválida.')
        with self.db.transaction() as con:
            existing = con.execute('SELECT id FROM deposits WHERE request_key=?',(request_key,)).fetchone()
            if existing:
                return existing[0]
            parcel = self._installment(installment_id,con)
            if parcel['archived']:
                raise ValueError('Reative o desafio antes de registrar novos depósitos.')
            if mode == 'new_transfer':
                transfer_id = self.finance._transfer(con,source,target,value,when,'Depósito em desafio',request_key+'-transfer')
            elif mode == 'existing_transfer':
                transfer = self.finance._get(con,'transfers',transfer_id)
                if transfer['voided_at'] or transfer['amount_cents']!=value or transfer['date']!=when:
                    raise ValueError('O depósito deve usar o valor integral e a data da transferência escolhida.')
            else:
                transfer_id = None
            if transfer_id and con.execute('SELECT 1 FROM deposits WHERE transfer_id=? AND voided_at IS NULL',(transfer_id,)).fetchone():
                raise ValueError('Esta transferência já está vinculada a um depósito. Escolha outra para evitar duplicar o progresso.')
            ident = con.execute('''INSERT INTO deposits(request_key,installment_id,amount_cents,actual_date,mode,transfer_id,notes)
                VALUES (?,?,?,?,?,?,?)''',(request_key,installment_id,value,when,'transfer' if transfer_id else 'progress',transfer_id,notes)).lastrowid
            con.execute('INSERT INTO deposit_events(deposit_id,action,new_cents,new_date,reason) VALUES (?,?,?,?,?)', (ident,'created',value,when,'Depósito confirmado. '+('Transferência vinculada.' if transfer_id else 'Somente progresso; contas não alteradas.')))
            touch_challenge(con,installment_id)
            return ident

    def correct_deposit(self, ident,value,when,reason,*,expected_revision,notes=''):
        amount(value)
        when, reason = iso(when), name(reason,4000)
        if when>date.today().isoformat() or len(notes)>4000:
            raise ValueError('Confira a data realizada e as observações.')
        with self.db.transaction() as con:
            old = con.execute('SELECT * FROM deposits WHERE id=?',(ident,)).fetchone()
            if not old or old['voided_at'] or old['revision'] != expected_revision:
                raise ValueError('O depósito mudou ou foi estornado. Reabra a lista de depósitos.')
            if old['transfer_id']:
                transfer = self.finance._get(con,'transfers',old['transfer_id'])
                for account_id in (transfer['source_id'],transfer['target_id']):
                    if when<self.finance._get(con,'accounts',account_id)['reference_date']:
                        raise ValueError('A data não pode preceder a referência das contas vinculadas.')
                con.execute('UPDATE transfers SET amount_cents=?,date=?,revision=revision+1 WHERE id=?',(value,when,old['transfer_id']))
                sync_transfer_deposit(con,old['transfer_id'],value=value,when=when,reason=reason)
                con.execute('UPDATE deposits SET notes=? WHERE id=?',(notes,ident))
            else:
                con.execute('UPDATE deposits SET amount_cents=?,actual_date=?,notes=?,revision=revision+1 WHERE id=?',(value,when,notes,ident))
                deposit_event(con,old,'corrected',value,when,reason)
                touch_challenge(con,old['installment_id'])

    def void_deposit(self, ident,reason,*,expected_revision,void_transfer=False):
        reason = name(reason,4000)
        with self.db.transaction() as con:
            old = con.execute('SELECT * FROM deposits WHERE id=?',(ident,)).fetchone()
            if not old:
                raise ValueError('Depósito não encontrado.')
            if old['voided_at']:
                return
            if old['revision'] != expected_revision:
                raise ValueError('O depósito mudou. Reabra a lista antes de estornar.')
            if old['transfer_id'] and void_transfer:
                sync_transfer_deposit(con,old['transfer_id'],void=True,reason=reason)
                con.execute('UPDATE transfers SET voided_at=?,revision=revision+1 WHERE id=?',(datetime.now().isoformat(),old['transfer_id']))
            else:
                con.execute('UPDATE deposits SET voided_at=?,revision=revision+1 WHERE id=?',(datetime.now().isoformat(),ident))
                deposit_event(con,old,'voided',0,None,reason)
                touch_challenge(con,old['installment_id'])
