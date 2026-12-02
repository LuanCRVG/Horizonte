"""Sincronização explícita: comandos idempotentes, conflitos e foto canônica.

O telefone nunca substitui o SQLite do Windows. Toda alteração passa pelos
mesmos serviços da interface, com transação e controle de versão.
"""
import base64
from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid

from horizonte.services.finance import FinanceService
from horizonte.services.receipts import ReceiptImage, ReceiptService, validate_image
from horizonte.services.recurrences import RecurrenceService, month_add

PROTOCOL = 1
MAX_OPERATIONS = 100


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def identifier(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError('Identificador de sincronização inválido.')
    return value


class SyncConflict(ValueError):
    def __init__(self, current):
        super().__init__('Este lançamento também mudou no computador. Escolha qual versão manter.')
        self.current = current


class LocalSyncService:
    def __init__(self, db):
        self.db = db
        self.finance = FinanceService(db)

    def database_id(self):
        with self.db.transaction():
            value = self.db.get_setting('sync_database_id')
            if not value:
                value = str(uuid.uuid4())
                self.db.set_setting('sync_database_id', value)
            return value

    def pair(self, device_key, name):
        identifier(device_key)
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
            raise ValueError('Informe um nome de aparelho válido.')
        token = secrets.token_urlsafe(32)
        with self.db.transaction() as con:
            old = con.execute('SELECT id FROM sync_devices WHERE device_key=?', (device_key,)).fetchone()
            if old:
                # Reparear exige novo QR e invalida a credencial anterior.
                con.execute('UPDATE sync_devices SET name=?,secret_hash=?,revoked_at=NULL WHERE id=?',
                            (name.strip(), hashlib.sha256(token.encode()).hexdigest(), old['id']))
            else:
                con.execute('INSERT INTO sync_devices(device_key,name,secret_hash,created_at) VALUES (?,?,?,?)',
                            (device_key, name.strip(), hashlib.sha256(token.encode()).hexdigest(), now()))
        return dict(device_key=device_key, token=token, database_id=self.database_id(), protocol=PROTOCOL)

    def authenticate(self, device_key, token):
        if not isinstance(device_key, str) or not isinstance(token, str) or len(token) > 128:
            raise PermissionError('Aparelho não autorizado.')
        row = self.db.conn.execute('SELECT * FROM sync_devices WHERE device_key=? AND revoked_at IS NULL', (device_key,)).fetchone()
        if row is None or not hmac.compare_digest(row['secret_hash'], hashlib.sha256(token.encode()).hexdigest()):
            raise PermissionError('Aparelho não autorizado. Leia um novo QR Code no computador.')
        return row['id']

    def revoke(self, ident):
        with self.db.transaction() as con:
            con.execute('UPDATE sync_devices SET revoked_at=? WHERE id=?', (now(), ident))

    def devices(self):
        return self.db.conn.execute('SELECT id,name,last_seen,revoked_at FROM sync_devices ORDER BY id').fetchall()

    def entry(self, ident):
        row = self.db.conn.execute('SELECT * FROM entries WHERE id=? AND deleted_at IS NULL', (ident,)).fetchone()
        if row is None:
            return None
        value = dict(row)
        value['_version'] = digest(value)
        return value

    def snapshot(self, requested_reference=None):
        with self.db.transaction() as con:
            # Mesma janela de geração que o Windows: não cria receitas em duplicidade.
            through = month_add(date.today().replace(day=1).isoformat(), 12)
            if requested_reference:
                from horizonte.services.finance import iso
                from horizonte.services.recurrences import month
                through = max(through,month(iso(requested_reference)))
                if through>month_add(date.today().replace(day=1).isoformat(),1199):
                    raise ValueError('Escolha um período dentro dos próximos 100 anos.')
            RecurrenceService(self.db).generate_through(through)
            from horizonte.services.mobile_management import MobileManagement
            management = MobileManagement(self)
            def table(name, where=''):
                entity = 'series' if name == 'recurring_series' else name
                return [management.record(entity, r['id']) if entity in ('accounts','categories','transfers','budgets','challenges','deposits','series','savings_records') else dict(r)
                        for r in con.execute(f'SELECT * FROM {name} {where} ORDER BY id')]
            entries = [self.entry(r['id']) for r in con.execute('SELECT id FROM entries WHERE deleted_at IS NULL ORDER BY id')]
            return dict(protocol=PROTOCOL, database_id=self.database_id(), generated_at=now(),
                        accounts=table('accounts'), categories=table('categories'), entries=entries,
                        series=table('recurring_series'), rules=table('recurring_rules'),
                        transfers=table('transfers', 'WHERE voided_at IS NULL'),
                        challenges=table('challenges'), installments=table('installments'),
                        deposits=table('deposits', 'WHERE voided_at IS NULL'), deposit_history=table('deposits'),
                        transfer_history=table('transfers'), budgets=table('budgets'), deposit_events=table('deposit_events'),
                        challenge_changes=table('challenge_changes'), recurrence_changes=table('recurrence_changes'),
                        recurring_entries=table('entries', 'WHERE series_id IS NOT NULL'), savings_records=table('savings_records'), capabilities=['management_v1','savings_v1'],
                        receipts=[management.record('receipts',r['id']) for r in con.execute('''SELECT r.id
                            FROM receipts r JOIN entries e ON e.id=r.entry_id WHERE e.deleted_at IS NULL ORDER BY r.id''')])

    def _target(self, device_id, target):
        if type(target) is int and target > 0:
            return target
        if isinstance(target, str) and target.startswith('new:'):
            key = identifier(target[4:])
            row = self.db.conn.execute('SELECT result_json FROM sync_operations WHERE device_id=? AND operation_key=?', (device_id, key)).fetchone()
            if row:
                return json.loads(row['result_json'])['entry_id']
        raise ValueError('Sincronize primeiro a criação deste lançamento.')

    def _apply(self, device_id, operation):
        action = operation.get('action')
        from horizonte.services.mobile_management import MobileManagement
        management = MobileManagement(self)
        if action == 'manage':
            return management.apply(device_id, operation)
        entry_id = None
        if action != 'create':
            entry_id = self._target(device_id, operation.get('target'))
            current = self.entry(entry_id)
            if action != 'receipt' and (current is None or operation.get('base_version') != current['_version']):
                raise SyncConflict(current)
        if action in ('create', 'update'):
            value = operation.get('values')
            if not isinstance(value, dict):
                raise ValueError('Dados do lançamento ausentes.')
            fields = dict(description=value.get('description'), kind=value.get('kind'), value=value.get('amount_cents'),
                          account_id=management.reference(device_id,value.get('account_id'),'accounts'), category_id=management.reference(device_id,value.get('category_id'),'categories'), due=value.get('due_date'),
                          status=value.get('status'), paid=value.get('paid_date'), notes=value.get('notes', ''),
                          request_key=f"mobile:{device_id}:{operation['id']}")
            if entry_id:
                fields.update(entry_id=entry_id, expected_revision=current['revision'])
            repeat = operation.get('repeat', 'none')
            if repeat != 'none' and (action == 'create' or not current['series_id']):
                service = RecurrenceService(self.db)
                if repeat == 'monthly':
                    series = service.create(fields, operation.get('due_day',int(fields['due'][-2:])), fields['request_key'],end_month=operation.get('end_month'))
                elif repeat == 'installments':
                    series = service.create_installments(fields, operation.get('count'), operation.get('basis'), fields['request_key'])
                else:
                    raise ValueError('Repetição inválida.')
                entry_id = self.db.conn.execute('SELECT id FROM entries WHERE series_id=? ORDER BY occurrence_month LIMIT 1', (series,)).fetchone()[0]
            elif entry_id and operation.get('propagate_due') is True:
                from horizonte.services.entry_recurrences import EntryRecurrenceService
                series = management.record('series',current['series_id'])
                if series['_version'] != operation.get('series_version'):
                    raise SyncConflict(current)
                service = EntryRecurrenceService(self.db)
                preview = service.preview_due(entry_id,fields['due'],expected_revision=current['revision'])
                service.save_due(fields,preview_token=preview['token'])
            else:
                entry_id = self.finance.save_entry(**fields)
        elif action == 'delete':
            if operation.get('following') is True:
                from horizonte.services.entry_recurrences import EntryRecurrenceService
                if management.record('series',current['series_id'])['_version'] != operation.get('series_version'):
                    raise SyncConflict(current)
                service=EntryRecurrenceService(self.db)
                preview=service.preview_delete(entry_id,expected_revision=current['revision'])
                service.delete(entry_id,expected_revision=current['revision'],request_key=operation['id'],preview_token=preview['token'])
            else:
                self.finance.delete_entry(entry_id, expected_revision=current['revision'])
        elif action == 'receipt':
            content = base64.b64decode(operation.get('content', ''), validate=True)
            filename = operation.get('filename', 'comprovante.jpg')
            if not isinstance(filename, str) or not 1 <= len(filename) <= 180 or '/' in filename or '\\' in filename:
                raise ValueError('Nome de imagem inválido.')
            receipt = ReceiptImage(filename, validate_image(content), content, hashlib.sha256(content).hexdigest())
            ReceiptService(self.db).add(entry_id, [receipt])
        else:
            raise ValueError('Operação não suportada. Atualize os aplicativos.')
        return dict(id=operation['id'], status='applied', entry_id=entry_id)

    def synchronize(self, device_id, database_id, operations, requested_reference=None):
        if database_id != self.database_id():
            raise ValueError('Esta conexão pertence a outro banco ou a um banco restaurado. Nenhuma alteração foi aplicada. Refaça o vínculo.')
        if not isinstance(operations, list) or len(operations) > MAX_OPERATIONS:
            raise ValueError('Sincronize até 100 alterações por vez.')
        results = []
        with self.db.transaction() as con:
            # Revogação é conferida sob o mesmo bloqueio da aplicação dos comandos.
            if not con.execute('SELECT 1 FROM sync_devices WHERE id=? AND revoked_at IS NULL', (device_id,)).fetchone():
                raise PermissionError('Aparelho não autorizado.')
            for operation in operations:
                try:
                    if not isinstance(operation, dict):
                        raise ValueError('Operação inválida.')
                    key = identifier(operation.get('id'))
                    payload_hash = digest(operation)
                    previous = con.execute('SELECT * FROM sync_operations WHERE device_id=? AND operation_key=?', (device_id, key)).fetchone()
                    if previous:
                        if previous['payload_hash'] != payload_hash:
                            raise ValueError('Identificador repetido com conteúdo diferente.')
                        results.append(json.loads(previous['result_json']))
                        continue
                    with self.db.transaction():
                        result = self._apply(device_id, operation)
                        con.execute('INSERT INTO sync_operations(device_id,operation_key,payload_hash,result_json,created_at) VALUES (?,?,?,?,?)',
                                    (device_id, key, payload_hash, encode(result), now()))
                    results.append(result)
                except SyncConflict as exc:
                    results.append(dict(id=operation.get('id'), status='conflict', message=str(exc), current=exc.current))
                except (ValueError, TypeError, KeyError, AttributeError, sqlite3.IntegrityError) as exc:
                    results.append(dict(id=operation.get('id') if isinstance(operation, dict) else None, status='error',
                                        message=str(exc) if isinstance(exc, ValueError) else 'Confira os dados deste lançamento.'))
            con.execute('UPDATE sync_devices SET last_seen=? WHERE id=?', (now(), device_id))
            photo = self.snapshot(requested_reference)
        return dict(results=results, snapshot=photo)
