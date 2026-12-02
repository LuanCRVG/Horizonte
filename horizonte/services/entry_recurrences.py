"""Ações sobre uma ocorrência e suas próximas repetições, em uma só transação."""
from dataclasses import replace
from datetime import date
from hashlib import sha256

from horizonte.services.recurrences import RecurrenceService, RuleValues, due_date, month, month_add
from horizonte.services.finance import iso


class EntryRecurrenceService:
    def __init__(self, db):
        self.db = db
        self.recurrences = RecurrenceService(db)
        self.finance = self.recurrences.finance

    def _context(self, ident, expected_revision, *, following):
        row = self.finance.entry(ident)
        if row['revision'] != expected_revision:
            raise ValueError('O lançamento mudou. Reabra o formulário ou atualize a lista.')
        if row['series_id'] is None:
            raise ValueError('Este lançamento não pertence a uma recorrência.')
        today = date.today().isoformat()
        reference = row['occurrence_month']
        start = None if following and reference == '9999-12-01' else max(
            month_add(reference, 1) if following else reference, month(today))
        series = self.recurrences.get(row['series_id'])
        rules = [dict(r) for r in self.db.conn.execute(
            'SELECT * FROM recurring_rules WHERE series_id=? AND superseded=0 ORDER BY start_month,id', (row['series_id'],))]
        rows = [dict(r) for r in self.db.conn.execute(
            'SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month,id', (row['series_id'],))]
        token = sha256(repr((dict(row), dict(series), rules, rows, start, today)).encode()).hexdigest()
        return dict(entry=dict(row), mode=series['mode'], rules=rules, rows=rows, start=start, today=today, token=token)

    def preview_due(self, ident, due, *, expected_revision):
        with self.db.transaction():
            context = self._context(ident, expected_revision, following=True)
            due = iso(due)
            start = context['start']
            rules = [r for r in context['rules'] if start and (r['end_month'] is None or r['end_month'] >= start)]
            updates, preserved = [], 0
            for row in context['rows']:
                if not start or row['occurrence_month'] < start or row['deleted_at']:
                    continue
                rule = next((r for r in rules if r['start_month'] <= row['occurrence_month'] and
                             (r['end_month'] is None or r['end_month'] >= row['occurrence_month'])), None)
                if rule is None:
                    continue
                if row['status'] == 'paid' or row['is_exception'] or row['due_date'] < context['today']:
                    preserved += 1
                else:
                    updates.append(dict(row, new_due=due_date(row['occurrence_month'], int(due[-2:]))))
            context.update(due=due, day=int(due[-2:]), future_rules=rules, updates=updates,
                           changed=sum(r['due_date'] != r['new_due'] for r in updates), preserved=preserved)
            context['token'] = sha256(repr((context['token'], due)).encode()).hexdigest()
            return context

    def save_due(self, values, *, preview_token):
        ident = values['entry_id']
        key = f"entry-due:{ident}:{values['request_key']}"
        with self.db.transaction() as con:
            if con.execute('SELECT 1 FROM recurrence_changes WHERE request_key=?', (key,)).fetchone():
                return ident
            preview = self.preview_due(ident, values['due'], expected_revision=values['expected_revision'])
            if preview['token'] != preview_token:
                raise ValueError('A recorrência mudou. Confira novamente antes de salvar.')
            self.finance.save_entry(**values)
            series = preview['entry']['series_id']
            replacements = []
            for rule in preview['future_rules']:
                start = max(rule['start_month'], preview['start'])
                if rule['start_month'] < start:
                    con.execute('UPDATE recurring_rules SET end_month=? WHERE id=?', (month_add(start, -1), rule['id']))
                else:
                    con.execute('UPDATE recurring_rules SET superseded=1 WHERE id=?', (rule['id'],))
                replacements.append((rule, start))
            new_rules = []
            for rule, start in replacements:
                new_id = self.recurrences._insert_rule(con, series, start, rule['end_month'],
                    replace(RuleValues.from_row(rule), day=preview['day']))
                new_rules.append((start, rule['end_month'], new_id))
            for row in preview['updates']:
                rule_id = next(ident for start, end, ident in new_rules if start <= row['occurrence_month'] and
                               (end is None or end >= row['occurrence_month']))
                con.execute('UPDATE entries SET due_date=?,rule_id=?,revision=revision+1 WHERE id=?',
                            (row['new_due'], rule_id, row['id']))
            con.execute('INSERT INTO recurrence_changes(series_id,request_key,from_month,new_rule_id,action,changed_count,preserved_count) VALUES (?,?,?,?,?,?,?)',
                        (series, key, preview['start'] or preview['entry']['occurrence_month'],
                         new_rules[0][2] if new_rules else None, 'rescheduled', preview['changed'], preview['preserved']))
            return ident

    def preview_delete(self, ident, *, expected_revision):
        with self.db.transaction():
            context = self._context(ident, expected_revision, following=False)
            future = [r for r in context['rows'] if r['id'] != ident and
                      r['occurrence_month'] >= context['start'] and not r['deleted_at']]
            context['delete_ids'] = [r['id'] for r in future if r['status'] == 'pending' and r['due_date'] >= context['today']]
            context['preserved'] = len(future) - len(context['delete_ids'])
            return context

    def delete(self, ident, *, expected_revision, request_key, preview_token):
        key = f'entry-delete:{ident}:{request_key}'
        with self.db.transaction() as con:
            if con.execute('SELECT 1 FROM recurrence_changes WHERE request_key=?', (key,)).fetchone():
                return
            preview = self.preview_delete(ident, expected_revision=expected_revision)
            if preview['token'] != preview_token:
                raise ValueError('A recorrência mudou. Confira novamente antes de excluir.')
            self.finance.delete_entry(ident, expected_revision=expected_revision)
            series = preview['entry']['series_id']
            stop = self.recurrences.preview(series, preview['start'], stop=True)
            self.recurrences.change_future(series, preview['start'], None, key,
                                           preview_token=stop['token'], stop=True)
            # O encerramento geral preserva exceções. Aqui a exclusão das próximas
            # pendências, inclusive ajustes, foi confirmada explicitamente.
            for future_id in preview['delete_ids']:
                self.finance.delete_entry(future_id)
