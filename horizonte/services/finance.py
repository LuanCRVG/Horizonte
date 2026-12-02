from datetime import date, datetime
from horizonte.money import MAX_CENTS
from horizonte.category_styles import DEFAULT_ICON, DEFAULT_COLOR, validate_icon, normalize_color


def iso(value: str) -> str:
    try:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Data inválida.") from None
    return value


def amount(value: int, *, signed=False):
    if type(value) is not int or abs(value) > MAX_CENTS or (not signed and value <= 0):
        raise ValueError("Informe um valor válido em centavos inteiros.")
    return value


def name(value, limit=80):
    value = value.strip()
    if not 1 <= len(value) <= limit:
        raise ValueError(f"Preencha o nome/descrição com até {limit} caracteres.")
    return value


class FinanceService:
    def __init__(self, db):
        self.db = db

    def accounts(self, include_archived=True):
        return self.db.conn.execute("SELECT * FROM accounts WHERE (? OR archived=0) ORDER BY archived,name", (int(include_archived),)).fetchall()

    def categories(self, include_archived=True, kind=None):
        return self.db.conn.execute("SELECT * FROM categories WHERE (? OR archived=0) AND (? IS NULL OR kind=?) ORDER BY archived,kind,name", (int(include_archived), kind, kind)).fetchall()

    def save_account(self, label, kind, opening, reference, account_id=None):
        label, reference = name(label), iso(reference)
        amount(opening, signed=True)
        if kind not in ('Corrente', 'Dinheiro', 'Poupança', 'Outra'):
            raise ValueError("Tipo de conta inválido.")
        with self.db.transaction() as con:
            if account_id:
                old = self._get(con, 'accounts', account_id)
                if self._used(con, 'accounts', account_id) and (opening != old['opening_cents'] or reference != old['reference_date']):
                    raise ValueError("A conta já possui histórico. O saldo inicial e a data de referência estão protegidos.")
                con.execute("UPDATE accounts SET name=?,kind=?,opening_cents=?,reference_date=? WHERE id=?", (label, kind, opening, reference, account_id))
                return account_id
            return con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES (?,?,?,?)", (label, kind, opening, reference)).lastrowid

    def save_category(self, label, kind, category_id=None, *, icon_key=None, color=None):
        label = name(label)
        if kind not in ('income', 'expense'):
            raise ValueError("Tipo de categoria inválido.")
        with self.db.transaction() as con:
            if category_id:
                old = self._get(con, 'categories', category_id)
                if old['kind'] != kind and self._used(con, 'categories', category_id):
                    raise ValueError("Uma categoria utilizada não pode mudar de tipo.")
                icon_key = validate_icon(old['icon_key'] if icon_key is None else icon_key)
                color = normalize_color(old['color'] if color is None else color)
                con.execute("UPDATE categories SET name=?,kind=?,icon_key=?,color=? WHERE id=?", (label, kind, icon_key, color, category_id))
                return category_id
            icon_key = validate_icon(DEFAULT_ICON if icon_key is None else icon_key)
            color = normalize_color(DEFAULT_COLOR if color is None else color)
            return con.execute("INSERT INTO categories(name,kind,icon_key,color) VALUES (?,?,?,?)", (label, kind, icon_key, color)).lastrowid

    @staticmethod
    def _get(con, entity, ident):
        if entity not in ('accounts', 'categories', 'entries', 'transfers'):
            raise ValueError("Cadastro inválido.")
        row = con.execute(f"SELECT * FROM {entity} WHERE id=?", (ident,)).fetchone()
        if row is None:
            raise ValueError("Registro não encontrado. Atualize a tela.")
        return row

    @staticmethod
    def _used(con, entity, ident):
        if entity == 'accounts':
            return con.execute("SELECT EXISTS(SELECT 1 FROM entries WHERE account_id=? UNION ALL SELECT 1 FROM transfers WHERE source_id=? OR target_id=? UNION ALL SELECT 1 FROM recurring_rules WHERE account_id=?)", (ident, ident, ident,ident)).fetchone()[0]
        return con.execute("SELECT EXISTS(SELECT 1 FROM entries WHERE category_id=? UNION ALL SELECT 1 FROM recurring_rules WHERE category_id=? UNION ALL SELECT 1 FROM budgets WHERE category_id=?)", (ident,ident,ident)).fetchone()[0]

    def remove_or_archive(self, entity, ident):
        if entity not in ('accounts', 'categories'):
            raise ValueError("Cadastro inválido.")
        with self.db.transaction() as con:
            self._get(con, entity, ident)
            field = 'account_id' if entity=='accounts' else 'category_id'
            if con.execute(f"SELECT 1 FROM recurring_rules WHERE {field}=? AND superseded=0 AND (end_month IS NULL OR end_month>=?) LIMIT 1",(ident,date.today().replace(day=1).isoformat())).fetchone():
                raise ValueError('Este cadastro tem uma recorrência ativa. Encerre ou altere a recorrência antes de arquivá-lo.')
            if self._used(con, entity, ident):
                con.execute(f"UPDATE {entity} SET archived=1 WHERE id=?", (ident,))
                return 'archived'
            con.execute(f"DELETE FROM {entity} WHERE id=?", (ident,))
            return 'deleted'

    def reactivate(self, entity, ident):
        if entity not in ('accounts', 'categories'):
            raise ValueError("Cadastro inválido.")
        with self.db.transaction() as con:
            self._get(con, entity, ident)
            con.execute(f"UPDATE {entity} SET archived=0 WHERE id=?", (ident,))

    def save_entry(self, *, description, kind, value, account_id, category_id,
                   due, status, paid, notes='', request_key, entry_id=None, expected_revision=None):
        description, due = name(description, 160), iso(due)
        amount(value)
        if status not in ('pending', 'paid') or kind not in ('income', 'expense'):
            raise ValueError("Tipo ou situação inválidos.")
        if status == 'paid':
            paid = iso(paid)
            if paid > date.today().isoformat():
                raise ValueError("Uma realização não pode estar no futuro. Use a situação Pendente.")
        else:
            paid = None
        if len(notes) > 4000 or not request_key:
            raise ValueError("Observações muito longas ou identificador ausente.")
        with self.db.transaction() as con:
            if not entry_id:
                duplicate = con.execute("SELECT id FROM entries WHERE request_key=?", (request_key,)).fetchone()
                if duplicate:
                    return duplicate[0]
            old = self._get(con, 'entries', entry_id) if entry_id else None
            if old and old['deleted_at']:
                raise ValueError("Este lançamento foi excluído.")
            if old and expected_revision is not None and old['revision']!=expected_revision:
                raise ValueError('O lançamento mudou. Reabra o formulário antes de salvar.')
            account = self._get(con, 'accounts', account_id)
            category = self._get(con, 'categories', category_id)
            if (account['archived'] and (not old or old['account_id'] != account_id)) or (category['archived'] and (not old or old['category_id'] != category_id)):
                raise ValueError("Escolha uma conta e uma categoria ativas.")
            if category['kind'] != kind:
                raise ValueError("A categoria deve corresponder ao tipo do lançamento.")
            if paid and paid < account['reference_date']:
                raise ValueError("O pagamento deve ocorrer a partir da data de referência da conta.")
            values = (description, kind, value, account_id, category_id, due, status, paid, notes)
            if entry_id:
                con.execute("UPDATE entries SET description=?,kind=?,amount_cents=?,account_id=?,category_id=?,due_date=?,status=?,paid_date=?,notes=? WHERE id=?", (*values, entry_id))
                exception = old['series_id'] and (description,kind,value,account_id,category_id,due,notes)!=(old['description'],old['kind'],old['amount_cents'],old['account_id'],old['category_id'],old['due_date'],old['notes'])
                con.execute('UPDATE entries SET revision=revision+1,is_exception=CASE WHEN ? THEN 1 ELSE is_exception END WHERE id=?',(int(bool(exception)),entry_id))
                if old['series_id']:
                    con.execute('UPDATE recurring_series SET revision=revision+1 WHERE id=?',(old['series_id'],))
                con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('entry',?,'edited')", (entry_id,))
                return entry_id
            return con.execute("INSERT INTO entries(description,kind,amount_cents,account_id,category_id,due_date,status,paid_date,notes,request_key) VALUES (?,?,?,?,?,?,?,?,?,?)", (*values, request_key)).lastrowid

    def entry(self, ident):
        row = self.db.conn.execute('''SELECT e.*,a.name account_name,c.name category_name
            FROM entries e JOIN accounts a ON a.id=e.account_id
            JOIN categories c ON c.id=e.category_id WHERE e.id=?''',(ident,)).fetchone()
        if row is None or row['deleted_at']:
            raise ValueError('Este lançamento não está mais disponível. Atualize a lista.')
        return row

    def settle_entry(self, ident, value, when, *, expected_revision):
        """Quita uma ocorrência existente; não cria movimentações adicionais."""
        with self.db.transaction() as con:
            row = self.entry(ident)
            if row['status'] != 'pending':
                raise ValueError('Este lançamento já foi pago ou recebido. Atualize a lista.')
            if row['revision'] != expected_revision:
                raise ValueError('O lançamento mudou. Reabra a baixa para conferir os dados.')
            result = self.save_entry(description=row['description'],kind=row['kind'],
                value=value,account_id=row['account_id'],category_id=row['category_id'],
                due=row['due_date'],status='paid',paid=when,notes=row['notes'],
                request_key=row['request_key'],entry_id=ident,expected_revision=expected_revision)
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('entry',?,'settled')",(ident,))
            return result

    def delete_entry(self, ident, *, expected_revision=None):
        with self.db.transaction() as con:
            row = self._get(con, 'entries', ident)
            if row['deleted_at']:
                return
            if expected_revision is not None and row['revision'] != expected_revision:
                raise ValueError('O lançamento mudou. Atualize a lista antes de excluir.')
            con.execute("UPDATE entries SET deleted_at=? WHERE id=?", (datetime.now().isoformat(), ident))
            if row['series_id']:
                con.execute('UPDATE entries SET is_exception=1,recurrence_cancelled=0,revision=revision+1 WHERE id=?',(ident,))
                con.execute('UPDATE recurring_series SET revision=revision+1 WHERE id=?',(row['series_id'],))
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('entry',?,'deleted')", (ident,))

    def transfer(self, source, target, value, when, description, request_key):
        with self.db.transaction() as con:
            return self._transfer(con, source, target, value, when, description, request_key)

    def _transfer(self, con, source, target, value, when, description, request_key):
        amount(value)
        when = iso(when)
        if source == target:
            raise ValueError("Escolha duas contas diferentes.")
        if when > date.today().isoformat():
            raise ValueError("Transferências são realizadas. Escolha hoje ou uma data passada.")
        if len(description) > 160 or not request_key:
            raise ValueError("Descrição muito longa ou identificador ausente.")
        duplicate = con.execute("SELECT id FROM transfers WHERE request_key=?", (request_key,)).fetchone()
        if duplicate:
            return duplicate[0]
        for ident in (source, target):
            account = self._get(con, 'accounts', ident)
            if account['archived'] or when < account['reference_date']:
                raise ValueError("As contas precisam estar ativas e a transferência deve ser posterior ou igual às datas de referência.")
        return con.execute("INSERT INTO transfers(source_id,target_id,amount_cents,date,description,request_key) VALUES (?,?,?,?,?,?)", (source, target, value, when, description.strip(), request_key)).lastrowid

    def void_transfer(self, ident):
        with self.db.transaction() as con:
            row = self._get(con, 'transfers', ident)
            if row['voided_at']:
                return
            from horizonte.services.challenges import sync_transfer_deposit
            sync_transfer_deposit(con, ident, void=True, reason='Transferência estornada no menu Lançamentos.')
            con.execute("UPDATE transfers SET voided_at=COALESCE(voided_at,?) WHERE id=?", (datetime.now().isoformat(), ident))

    def transfer_impact(self, ident):
        return self.db.conn.execute('''SELECT d.*,c.name challenge_name FROM deposits d
            JOIN installments i ON i.id=d.installment_id JOIN challenges c ON c.id=i.challenge_id
            WHERE d.transfer_id=? AND d.voided_at IS NULL''', (ident,)).fetchone()

    def correct_transfer(self, ident, source, target, value, when, description, reason, *, expected_revision=None):
        amount(value)
        when = iso(when)
        reason = name(reason,4000)
        if when > date.today().isoformat() or source == target or len(description)>160:
            raise ValueError('Confira a data, a descrição e as duas contas da transferência.')
        with self.db.transaction() as con:
            old = self._get(con,'transfers',ident)
            if old['voided_at'] or (expected_revision is not None and old['revision'] != expected_revision):
                raise ValueError('A transferência mudou ou foi estornada. Reabra o formulário.')
            for field, account_id in (('source_id',source),('target_id',target)):
                account = self._get(con,'accounts',account_id)
                if when < account['reference_date'] or (account['archived'] and old[field] != account_id):
                    raise ValueError('Confira a conta e sua data de referência.')
            con.execute('UPDATE transfers SET source_id=?,target_id=?,amount_cents=?,date=?,description=?,revision=revision+1 WHERE id=?', (source,target,value,when,description,ident))
            from horizonte.services.challenges import sync_transfer_deposit
            sync_transfer_deposit(con,ident,value=value,when=when,reason=reason)

    def transfers(self, start, end):
        return self.db.conn.execute("""SELECT t.*,a.name source_name,b.name target_name FROM transfers t
            JOIN accounts a ON a.id=t.source_id JOIN accounts b ON b.id=t.target_id
            WHERE t.date BETWEEN ? AND ? ORDER BY t.date DESC,t.id DESC""", (iso(start), iso(end))).fetchall()

    def entries(self, start, end, *, query='', account_id=None, category_id=None, status=None, basis='movement', kind=None):
        if start > end:
            raise ValueError("O início do período deve ser anterior ao fim.")
        column = 'e.due_date' if basis == 'due' else "COALESCE(e.paid_date,e.due_date)"
        return self.db.conn.execute(f"""SELECT e.*,a.name account_name,c.name category_name
            FROM entries e JOIN accounts a ON a.id=e.account_id JOIN categories c ON c.id=e.category_id
            WHERE e.deleted_at IS NULL AND {column} BETWEEN ? AND ?
            AND instr(search_fold(e.description || ' ' || e.notes),search_fold(?))>0
            AND (? IS NULL OR e.account_id=?) AND (? IS NULL OR e.category_id=?)
            AND (? IS NULL OR e.status=?) AND (? IS NULL OR e.kind=?) ORDER BY {column} DESC,e.id DESC""",
            (iso(start), iso(end), query, account_id, account_id, category_id, category_id, status, status,kind,kind)).fetchall()

    def balances(self, asof=None):
        asof = iso(asof or date.today().isoformat())
        return self.db.conn.execute("""WITH movements AS (
            SELECT account_id, CASE kind WHEN 'income' THEN amount_cents ELSE -amount_cents END delta
            FROM entries WHERE deleted_at IS NULL AND status='paid' AND paid_date<=?
            UNION ALL SELECT source_id,-amount_cents FROM transfers WHERE voided_at IS NULL AND date<=?
            UNION ALL SELECT target_id,amount_cents FROM transfers WHERE voided_at IS NULL AND date<=?
        ) SELECT a.*, a.opening_cents + COALESCE((SELECT SUM(delta) FROM movements m WHERE m.account_id=a.id),0) balance
        FROM accounts a WHERE a.reference_date<=? ORDER BY a.archived,a.name""", (asof, asof, asof, asof)).fetchall()

    def summary(self, start, end):
        rows = self.entries(start, end)
        result = {key: 0 for key in ('income', 'expense', 'pending_income', 'pending_expense')}
        for row in rows:
            result[('pending_' if row['status'] == 'pending' else '') + row['kind']] += row['amount_cents']
        result['result'] = result['income'] - result['expense']
        result['balance'] = sum(row['balance'] for row in self.balances(end))
        return result
