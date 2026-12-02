"""Limpeza integral dos dados financeiros, com backup e transação única."""
from datetime import datetime

from horizonte.db import SCHEMA_VERSION


# Filhos antes dos pais: mantém as chaves estrangeiras ativas durante a limpeza.
DATA_TABLES = (
    'investment_snapshots','investment_cashflows',
    'investment_trades',
    'investment_positions',
    'sync_operations', 'sync_devices',
    'savings_records',
    'receipts',
    'schedule_changes', 'challenge_changes', 'deposit_events', 'deposits',
    'installments', 'challenges', 'recurrence_changes', 'entries',
    'recurring_rules', 'recurring_series', 'budgets', 'transfers',
    'categories', 'accounts', 'audit',
)
PRESERVED_SETTINGS = (
    'update_repository','update_auto',
    'theme', 'backup_directory', 'backup_retention', 'last_backup', 'last_backup_path',
)


class ResetService:
    def __init__(self, db, backup):
        if backup.db is not db:
            raise ValueError('O backup precisa usar o mesmo banco da limpeza.')
        self.db, self.backup = db, backup

    def reset(self):
        """A interface confirma antes. Retorna a cópia verificada anterior à limpeza."""
        if self.db.conn.in_transaction:
            raise ValueError('Conclua a operação atual antes de zerar os dados.')
        version = self.db.conn.execute('PRAGMA data_version').fetchone()[0]
        # Não entra em uma transação de escrita antes do snapshot: o backup SQLite
        # da própria conexão ficaria bloqueado. A versão é conferida sob bloqueio
        # de escrita depois, para rejeitar qualquer alteração externa nesse intervalo.
        safety = self.backup.create(reason='pre-limpeza', folder=self.backup.local_folder)
        with self.db.transaction() as con:
            if con.execute('PRAGMA data_version').fetchone()[0] != version:
                raise ValueError('Os dados mudaram durante o backup. Nada foi apagado. Feche outras instâncias e tente novamente.')
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if tables != set(DATA_TABLES) | {'settings'} or con.execute('PRAGMA user_version').fetchone()[0] != SCHEMA_VERSION:
                raise ValueError('A estrutura do banco não é compatível com a limpeza. Nenhum dado foi apagado.')
            for table in DATA_TABLES:
                con.execute(f'DELETE FROM {table}')
            placeholders = ','.join('?' for _ in PRESERVED_SETTINGS)
            con.execute(f'DELETE FROM settings WHERE key NOT IN ({placeholders})', PRESERVED_SETTINGS)
            self.db.set_setting('data_reset_at', datetime.now().isoformat(timespec='seconds'))
        return safety
