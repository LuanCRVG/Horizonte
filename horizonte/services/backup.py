"""Snapshots SQLite e restauração em arquivo temporário com troca atômica."""
from datetime import date, datetime
from contextlib import closing
from pathlib import Path
import os
import sqlite3
import uuid

from horizonte.db import APP_ID, SCHEMA_VERSION, Database, snapshot
from horizonte.category_styles import validate_icon, normalize_color


def validate_backup(path: Path):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Selecione um arquivo de backup existente.")
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as con:
            con.execute('PRAGMA trusted_schema=OFF')
            if con.execute('PRAGMA application_id').fetchone()[0] != APP_ID:
                raise ValueError("O arquivo não é um backup do Horizonte.")
            version = con.execute('PRAGMA user_version').fetchone()[0]
            if not 1 <= version <= SCHEMA_VERSION:
                raise ValueError("A versão do backup não é compatível com esta versão do aplicativo.")
            if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError("O backup está danificado.")
            if con.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError("O backup contém referências inconsistentes.")
            required = {'accounts', 'categories', 'entries', 'transfers', 'settings', 'audit'}
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not required <= tables:
                raise ValueError("O backup está incompleto.")
            # Exercita as colunas esperadas, não apenas nomes de tabelas.
            con.execute('SELECT name,kind,opening_cents,reference_date,archived FROM accounts LIMIT 0')
            con.execute('SELECT name,kind,archived FROM categories LIMIT 0')
            con.execute('SELECT request_key,description,kind,amount_cents,account_id,category_id,due_date,status,paid_date,notes,deleted_at FROM entries LIMIT 0')
            con.execute('SELECT request_key,source_id,target_id,amount_cents,date,description,voided_at FROM transfers LIMIT 0')
            con.execute('SELECT key,value FROM settings LIMIT 0')
            con.execute('SELECT at,entity,entity_id,action FROM audit LIMIT 0')
            if version >= 2:
                con.execute('SELECT name,description,start_month,duration,mode,first_cents,increment_cents,target_cents,due_day,revision,archived FROM challenges LIMIT 0')
                con.execute('SELECT challenge_id,reference_month,due_date,planned_cents,active FROM installments LIMIT 0')
                con.execute('SELECT request_key,installment_id,amount_cents,actual_date,mode,transfer_id,notes,voided_at,revision FROM deposits LIMIT 0')
                con.execute('SELECT deposit_id,at,action,old_cents,new_cents,old_date,new_date,reason FROM deposit_events LIMIT 0')
                con.execute('SELECT challenge_id,request_key,old_total,new_total,description FROM challenge_changes LIMIT 0')
                con.execute('SELECT change_id,installment_id,old_cents,new_cents,old_due,new_due,old_active,new_active FROM schedule_changes LIMIT 0')
                inconsistent = con.execute('''SELECT 1 FROM deposits d JOIN transfers t ON t.id=d.transfer_id
                    WHERE d.voided_at IS NULL AND (t.voided_at IS NOT NULL OR t.amount_cents<>d.amount_cents OR t.date<>d.actual_date) LIMIT 1''').fetchone()
                if inconsistent:
                    raise ValueError('O backup contém um vínculo de depósito inconsistente.')
            if version>=3:
                con.execute('SELECT generated_through,revision FROM recurring_series LIMIT 0')
                con.execute('SELECT series_id,start_month,end_month,description,kind,amount_cents,account_id,category_id,due_day,notes,superseded FROM recurring_rules LIMIT 0')
                con.execute('SELECT series_id,occurrence_month,rule_id,is_exception,recurrence_cancelled,revision FROM entries LIMIT 0')
                con.execute('SELECT series_id,request_key,from_month,new_rule_id,action,changed_count,preserved_count FROM recurrence_changes LIMIT 0')
                con.execute('SELECT month,category_id,limit_cents FROM budgets LIMIT 0')
                if con.execute('SELECT 1 FROM recurring_series s WHERE NOT EXISTS(SELECT 1 FROM recurring_rules r WHERE r.series_id=s.id) LIMIT 1').fetchone():
                    raise ValueError('O backup contém uma recorrência sem regra.')
                if con.execute('''SELECT 1 FROM recurring_rules a JOIN recurring_rules b ON a.series_id=b.series_id AND a.id<b.id
                    WHERE a.superseded=0 AND b.superseded=0 AND a.start_month<=COALESCE(b.end_month,'9999-12-01') AND b.start_month<=COALESCE(a.end_month,'9999-12-01') LIMIT 1''').fetchone():
                    raise ValueError('O backup contém regras mensais sobrepostas.')
                if con.execute('''SELECT 1 FROM entries e LEFT JOIN recurring_rules r ON r.id=e.rule_id
                    WHERE (e.series_id IS NOT NULL OR e.rule_id IS NOT NULL OR e.occurrence_month IS NOT NULL)
                    AND (r.id IS NULL OR r.series_id<>e.series_id OR e.series_id IS NULL OR e.occurrence_month IS NULL) LIMIT 1''').fetchone():
                    raise ValueError('O backup contém uma ocorrência recorrente inconsistente.')
            if version>=4:
                con.execute('SELECT mode,installment_count,installment_total_cents FROM recurring_series LIMIT 0')
                con.execute('SELECT installment_number FROM entries LIMIT 0')
                if con.execute("""SELECT 1 FROM recurring_series WHERE mode NOT IN ('monthly','installments')
                    OR (mode='monthly' AND (installment_count IS NOT NULL OR installment_total_cents IS NOT NULL))
                    OR (mode='installments' AND (installment_count IS NULL OR typeof(installment_count)<>'integer' OR installment_count NOT BETWEEN 2 AND 600
                    OR installment_total_cents IS NULL OR typeof(installment_total_cents)<>'integer' OR installment_total_cents<installment_count OR installment_total_cents>99999999999999)) LIMIT 1""").fetchone():
                    raise ValueError('O backup contém um parcelamento inválido.')
                if con.execute("""SELECT 1 FROM entries e LEFT JOIN recurring_series s ON s.id=e.series_id
                    WHERE (s.mode='installments' AND (e.installment_number IS NULL OR e.installment_number NOT BETWEEN 1 AND s.installment_count))
                    OR (e.installment_number IS NOT NULL AND (s.id IS NULL OR s.mode<>'installments')) LIMIT 1""").fetchone():
                    raise ValueError('O backup contém uma parcela inconsistente.')
                if con.execute('SELECT 1 FROM entries WHERE installment_number IS NOT NULL GROUP BY series_id,installment_number HAVING count(*)>1 LIMIT 1').fetchone():
                    raise ValueError('O backup contém parcelas duplicadas.')
            if version>=5:
                for icon_key, color in con.execute('SELECT icon_key,color FROM categories'):
                    validate_icon(icon_key)
                    normalize_color(color)
            if version>=6:
                from horizonte.services.receipts import validate_image
                import hashlib
                for mime,content,digest in con.execute('SELECT media_type,content,sha256 FROM receipts'):
                    if validate_image(content)!=mime or hashlib.sha256(content).hexdigest()!=digest:
                        raise ValueError('O backup contém um comprovante inconsistente.')
            if version >= 7:
                con.execute('SELECT device_key,name,secret_hash,created_at,last_seen,revoked_at FROM sync_devices LIMIT 0')
                con.execute('SELECT device_id,operation_key,payload_hash,result_json,created_at FROM sync_operations LIMIT 0')
            if version >= 8:
                from horizonte.services.surplus import allocation
                from horizonte.services.recurrences import month
                for row in con.execute('SELECT reference_month,half,available_cents,reserve_bps,planned_cents,saved_cents,revision,created_at,updated_at FROM savings_records'):
                    reference,half,available,bps,planned,saved,*_ = row
                    if (month(reference)!=reference or type(half) is not int or half not in (1,2)
                            or type(available) is not int or not 0<available<=99999999999999
                            or type(saved) is not int or not 0<=saved<=99999999999999
                            or type(planned) is not int or planned<=0 or allocation(available,bps)['reserve']!=planned):
                        raise ValueError('O backup contém um registro de hábito inconsistente.')
                if con.execute('SELECT 1 FROM savings_records GROUP BY reference_month,half HAVING count(*)>1').fetchone():
                    raise ValueError('O backup contém quinzenas de hábito duplicadas.')
            if version >= 9:
                from horizonte.services.investments import valid_position,InvestmentService
                cursor=con.execute('SELECT symbol,name,asset_class,sector,quantity_units,average_units,price_units,balance_cents,principal_cents,price_as_of,checked_at,price_source,in_plan,weight,notes,revision FROM investment_positions')
                keys=[c[0] for c in cursor.description]
                for row in cursor:
                    values=dict(zip(keys,row));valid_position(values)
                    if type(values['revision']) is not int or values['revision']<0:raise ValueError('O backup contém uma posição de investimento inconsistente.')
                strategy=con.execute("SELECT value FROM settings WHERE key='investments_targets'").fetchone()
                if strategy:
                    import json
                    try:InvestmentService.validate_targets(json.loads(strategy[0]))
                    except (ValueError,TypeError):raise ValueError('O backup contém percentuais de investimentos inválidos.') from None
            if version >= 10:
                from horizonte.services.investment_trades import validate_history
                validate_history(con)
            if version >= 11:
                from horizonte.services.fixed_income import validate_fixed_income
                from horizonte.services.portfolio_history import validate_snapshots
                validate_fixed_income(con);validate_snapshots(con)
            return {
                'accounts': con.execute('SELECT count(*) FROM accounts').fetchone()[0],
                'entries': con.execute('SELECT count(*) FROM entries WHERE deleted_at IS NULL').fetchone()[0],
                'version': version,
            }
    except sqlite3.Error:
        raise ValueError("Não foi possível validar o arquivo. Use um backup SQLite íntegro do Horizonte.") from None


class BackupService:
    def __init__(self, db):
        self.db = db

    @property
    def local_folder(self):
        return self.db.path.parent / 'backups'

    @property
    def folder(self):
        return Path(self.db.get_setting('backup_directory', str(self.local_folder)))

    def create(self, *, reason='manual', folder=None):
        folder = Path(folder) if folder is not None else self.folder
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f'horizonte-{reason}-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.sqlite3'
        if target.resolve() == self.db.path.resolve():
            raise ValueError("O backup deve ficar separado do banco ativo.")
        snapshot(self.db.conn, target)
        validate_backup(target)
        self.db.set_setting('last_backup', datetime.now().isoformat(timespec='seconds'))
        self.db.set_setting('last_backup_path', str(target))
        if reason in ('diario', 'manual', 'pre-sincronizacao'):
            self._prune(folder)
        return target

    def _prune(self, folder):
        retention = max(1, min(365, int(self.db.get_setting('backup_retention', '30'))))
        # Cópias de segurança de migração/restauração são preservadas.
        files = sorted(
            [*folder.glob('horizonte-diario-*.sqlite3'), *folder.glob('horizonte-manual-*.sqlite3'), *folder.glob('horizonte-pre-sincronizacao-*.sqlite3')],
            key=lambda p: p.stat().st_mtime_ns, reverse=True,
        )
        for old in files[retention:]:
            try:
                old.unlink()
            except OSError:
                pass  # Falha de limpeza nunca invalida uma cópia concluída.

    def daily(self):
        today = date.today().isoformat()
        if self.db.get_setting('last_daily_backup') != today:
            result = self.create(reason='diario')
            self.db.set_setting('last_daily_backup', today)
            return result
        return None

    def restore(self, source: Path):
        source = Path(source)
        if source.resolve() == self.db.path.resolve():
            raise ValueError("Selecione um backup, não o banco ativo.")
        validate_backup(source)
        # A interface obtém confirmação ANTES de chamar este método.
        original_path = self.db.path
        staging = original_path.with_name(f'restore-{uuid.uuid4().hex}.sqlite3')
        local_settings = {key: self.db.get_setting(key) for key in ('backup_directory', 'backup_retention','theme')}
        closed = False
        replaced = False
        safety = None
        try:
            with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as incoming:
                snapshot(incoming, staging)
            details = validate_backup(staging)
            if details['version'] < SCHEMA_VERSION:
                migrated = Database(staging)
                migrated.close()
                validate_backup(staging)
            safety = self.create(reason='pre-restauracao', folder=self.local_folder)
            checkpoint = self.db.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
            if checkpoint[0] != 0:
                raise ValueError("O banco está ocupado. Feche outras instâncias antes de restaurar.")
            self.db.close()
            closed = True
            os.replace(staging, original_path)
            replaced = True
            self.db.conn = Database(original_path).conn
            closed = False
            for key, value in local_settings.items():
                if value:
                    self.db.set_setting(key, value)
            self.db.set_setting('last_backup', datetime.now().isoformat(timespec='seconds'))
            self.db.set_setting('last_backup_path', str(safety))
            self.db.set_setting('last_daily_backup', '')
            # Um telefone com alterações anteriores não pode ressuscitar dados restaurados.
            with self.db.transaction() as con:
                con.execute('UPDATE sync_devices SET revoked_at=?', (datetime.now().isoformat(),))
                con.execute('DELETE FROM sync_operations')
                self.db.set_setting('sync_database_id', str(uuid.uuid4()))
            return safety
        except BaseException:
            if replaced and safety:
                if not closed:
                    self.db.conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                    self.db.close()
                with closing(sqlite3.connect(safety)) as safe:
                    snapshot(safe, staging)
                os.replace(staging, original_path)
                self.db.conn = Database(original_path).conn
            elif closed:
                self.db.conn = Database(original_path).conn
            raise
        finally:
            staging.unlink(missing_ok=True)
