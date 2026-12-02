"""Registro declarado do hábito de guardar. Não altera contas ou desafios."""
from datetime import date, datetime, timezone
from horizonte.money import MAX_CENTS
from horizonte.services.recurrences import month
from horizonte.services.surplus import allocation


def progress(rows):
    rows = sorted(rows, key=lambda r: (r['reference_month'], r['half']))
    planned = sum(r['planned_cents'] for r in rows)
    saved = sum(r['saved_cents'] for r in rows)
    credited = sum(min(r['saved_cents'],r['planned_cents']) for r in rows)
    xp = sum(min(100,r['saved_cents']*100//r['planned_cents']) for r in rows)
    return dict(planned=planned,saved=saved,credited=credited,completed=sum(r['saved_cents']>=r['planned_cents'] for r in rows),
                xp=xp,level=1+xp//300,level_progress=xp%300,next_xp=300-xp%300,rows=rows)


class SavingsService:
    def __init__(self, db):
        self.db = db

    def all(self):
        return [dict(r) for r in self.db.conn.execute('SELECT * FROM savings_records ORDER BY reference_month,half')]

    def get(self, ident):
        row = self.db.conn.execute('SELECT * FROM savings_records WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise ValueError('Registro não encontrado. Atualize o histórico.')
        return row

    def save(self, reference, half, available, reserve_bps, saved, *, ident=None, expected_revision=None):
        if type(saved) is not int or not 0 <= saved <= MAX_CENTS:
            raise ValueError('Informe o total guardado, de R$ 0,00 até o limite monetário do app.')
        with self.db.transaction() as con:
            if ident is not None:
                old = self.get(ident)
                if old['revision'] != expected_revision:
                    raise ValueError('O registro mudou. Reabra para conferir antes de salvar.')
                # A referência de compromisso fica congelada; editar corrige o realizado.
                con.execute("UPDATE savings_records SET saved_cents=?,revision=revision+1,updated_at=? WHERE id=?",
                            (saved, datetime.now(timezone.utc).isoformat(), ident))
            else:
                reference = month(reference)
                if type(half) is not int or half not in (1,2):
                    raise ValueError('Escolha a primeira ou segunda quinzena.')
                first = reference[:8]+('01' if half==1 else '16')
                if first > date.today().isoformat():
                    raise ValueError('Registre quando a quinzena começar. O futuro fica apenas no planejamento.')
                if type(available) is not int or not 0 < available <= MAX_CENTS:
                    raise ValueError('Este período não tem sobra positiva para registrar o plano.')
                planned = allocation(available, reserve_bps)['reserve']
                if planned <= 0:
                    raise ValueError('Não há valor sugerido para guardar neste período.')
                if con.execute('SELECT 1 FROM savings_records WHERE reference_month=? AND half=?', (reference,half)).fetchone():
                    raise ValueError('Esta quinzena já foi registrada. Edite o total guardado para não duplicar.')
                ident = con.execute('''INSERT INTO savings_records(reference_month,half,available_cents,reserve_bps,planned_cents,saved_cents)
                    VALUES (?,?,?,?,?,?)''', (reference,half,available,reserve_bps,planned,saved)).lastrowid
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('saving',?,'saved')", (ident,))
            return ident

    def remove(self, ident, *, expected_revision):
        with self.db.transaction() as con:
            if self.get(ident)['revision'] != expected_revision:
                raise ValueError('O registro mudou. Atualize antes de excluir.')
            con.execute('DELETE FROM savings_records WHERE id=?', (ident,))
            con.execute("INSERT INTO audit(entity,entity_id,action) VALUES ('saving',?,'deleted')", (ident,))
