"""Comandos móveis passam pelos mesmos serviços usados nas telas Windows."""
import json

from horizonte.challenge_rules import Plan
from horizonte.services.budgets import BudgetService
from horizonte.services.challenges import ChallengeService
from horizonte.services.finance import FinanceService
from horizonte.services.receipts import ReceiptService
from horizonte.services.recurrences import RecurrenceService, RuleValues

ENTITIES = {'accounts', 'categories', 'transfers', 'budgets', 'challenges', 'deposits', 'series', 'receipts', 'savings_records'}


class MobileManagement:
    def __init__(self, sync):
        self.sync, self.db, self.finance = sync, sync.db, sync.finance

    def record(self, entity, ident):
        from horizonte.services.local_sync import digest
        if entity not in ENTITIES:
            raise ValueError('Cadastro inválido.')
        table = 'recurring_series' if entity == 'series' else entity
        if entity == 'receipts':
            row = self.db.conn.execute('SELECT id,entry_id,filename,media_type,sha256,length(content) size FROM receipts WHERE id=?', (ident,)).fetchone()
        else:
            row = self.db.conn.execute(f'SELECT * FROM {table} WHERE id=?', (ident,)).fetchone()
        if row is None:
            return None
        value = dict(row)
        context = value
        if entity == 'series':
            context = [value, [dict(r) for r in self.db.conn.execute('SELECT * FROM recurring_rules WHERE series_id=? ORDER BY id', (ident,))],
                       [dict(r) for r in self.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY id', (ident,))]]
        value['_version'] = digest(context)
        return value

    def reference(self, device_id, value, entity):
        if type(value) is int and value > 0:
            return value
        if isinstance(value, str) and value.startswith('step:'):
            if entity != 'installments':
                raise ValueError('Referência de etapa inválida.')
            challenge, reference = value[5:].rsplit(':', 1)
            ident = self.reference(device_id, int(challenge) if challenge.isdigit() else challenge, 'challenges')
            row = self.db.conn.execute('SELECT id FROM installments WHERE challenge_id=? AND reference_month=?', (ident, reference+'-01')).fetchone()
            if row:
                return row['id']
        if isinstance(value, str) and value.startswith('new:'):
            from horizonte.services.local_sync import identifier
            key = identifier(value[4:])
            row = self.db.conn.execute('SELECT result_json FROM sync_operations WHERE device_id=? AND operation_key=?', (device_id, key)).fetchone()
            if row:
                result = json.loads(row['result_json'])
                if result.get('entity') == entity:
                    return result['entity_id']
        raise ValueError('Sincronize primeiro a criação do cadastro relacionado.')

    def apply(self, device, op):
        from horizonte.services.local_sync import SyncConflict
        entity, command = op.get('entity'), op.get('command')
        if entity not in ENTITIES:
            raise ValueError('Cadastro inválido. Atualize os aplicativos.')
        values = dict(op.get('values') or {})
        for field, table in {'account_id':'accounts', 'category_id':'categories', 'source_id':'accounts',
                             'target_id':'accounts', 'transfer_id':'transfers', 'installment_id':'installments'}.items():
            if values.get(field) is not None:
                values[field] = self.reference(device, values[field], table)
        ident = self.reference(device, op['target'], entity) if op.get('target') is not None else None
        current = self.record(entity, ident) if ident else None
        if ident and (current is None or current['_version'] != op.get('base_version')):
            raise SyncConflict(current)
        key = f"mobile:{device}:{op['id']}"
        if entity in ('accounts', 'categories'):
            if command == 'save':
                if entity == 'accounts':
                    ident = self.finance.save_account(values.get('name'), values.get('kind'), values.get('opening_cents'), values.get('reference_date'), ident)
                else:
                    ident = self.finance.save_category(values.get('name'), values.get('kind'), ident, icon_key=values.get('icon_key'), color=values.get('color'))
            elif command == 'archive' and ident:
                self.finance.remove_or_archive(entity, ident)
            elif command == 'reactivate' and ident:
                self.finance.reactivate(entity, ident)
            else:
                raise ValueError('Ação de cadastro inválida.')
        elif entity == 'savings_records':
            from horizonte.services.savings import SavingsService
            service = SavingsService(self.db)
            if command == 'save':
                if not ident:
                    existing = self.db.conn.execute('SELECT id FROM savings_records WHERE reference_month=? AND half=?',
                                                   (values.get('reference_month'),values.get('half'))).fetchone()
                    if existing:
                        raise SyncConflict(self.record(entity,existing['id']))
                ident = service.save(values.get('reference_month'),values.get('half'),values.get('available_cents'),
                                     values.get('reserve_bps'),values.get('saved_cents'),ident=ident,
                                     expected_revision=current['revision'] if current else None)
            elif command == 'delete' and ident:
                service.remove(ident, expected_revision=current['revision'])
            else:
                raise ValueError('Ação do registro de hábito inválida.')
        elif entity == 'budgets':
            service = BudgetService(self.db)
            if command == 'save':
                existing = self.db.conn.execute('SELECT id FROM budgets WHERE month=? AND category_id=?', (values.get('month'), values.get('category_id'))).fetchone()
                if existing and not ident:
                    raise SyncConflict(self.record(entity, existing['id']))
                if ident and (current['month'], current['category_id']) != (values.get('month'), values.get('category_id')):
                    raise ValueError('Para mudar o mês ou categoria, remova o limite anterior e crie outro.')
                service.save(values.get('month'), values.get('category_id'), values.get('limit_cents'))
                ident = self.db.conn.execute('SELECT id FROM budgets WHERE month=? AND category_id=?', (values['month'], values['category_id'])).fetchone()[0]
            elif command == 'delete' and ident:
                service.remove(current['month'], current['category_id'])
            else:
                raise ValueError('Ação de orçamento inválida.')
        elif entity == 'transfers':
            if command == 'save':
                fields = (values.get('source_id'), values.get('target_id'), values.get('amount_cents'), values.get('date'), values.get('description', ''))
                if ident:
                    self.finance.correct_transfer(ident, *fields, values.get('reason', ''), expected_revision=current['revision'])
                else:
                    ident = self.finance.transfer(*fields, key)
            elif command == 'void' and ident:
                self.finance.void_transfer(ident)
            else:
                raise ValueError('Ação de transferência inválida.')
        elif entity == 'challenges':
            service = ChallengeService(self.db)
            if command == 'save':
                p = values.get('plan') or {}
                plan = Plan(**{k:p[k] for k in ('start','months','mode','first','increment','target','due_day') if k in p})
                preview = service.preview(plan, ident)
                rows = [{k:r[k] for k in ('reference','due','planned','preserved')} for r in preview['rows']]
                if values.get('preview_rows') != rows:
                    raise ValueError('O cronograma mudou. Confira a prévia atualizada antes de sincronizar.')
                ident = service.save(values.get('name'), values.get('description',''), plan, key,
                    challenge_id=ident, expected_revision=current['revision'] if current else None, preview_token=preview['token'])
            elif command in ('archive','reactivate') and ident:
                service.archive(ident, command == 'archive')
            else:
                raise ValueError('Ação de desafio inválida.')
        elif entity == 'deposits':
            service = ChallengeService(self.db)
            if command == 'save':
                if ident:
                    service.correct_deposit(ident, values.get('amount_cents'), values.get('actual_date'), values.get('reason',''),
                                            expected_revision=current['revision'], notes=values.get('notes',''))
                else:
                    ident = service.add_deposit(values.get('installment_id'), values.get('amount_cents'), values.get('actual_date'), key,
                        mode=values.get('mode','progress'), source=values.get('source_id'), target=values.get('target_id'),
                        transfer_id=values.get('transfer_id'), notes=values.get('notes',''))
            elif command == 'void' and ident:
                service.void_deposit(ident, values.get('reason',''), expected_revision=current['revision'], void_transfer=values.get('void_transfer') is True)
            else:
                raise ValueError('Ação de depósito inválida.')
        elif entity == 'series' and ident:
            service = RecurrenceService(self.db)
            stop = command == 'stop'
            if command not in ('future','stop'):
                raise ValueError('Ação de recorrência inválida.')
            rule = None if stop else RuleValues(values.get('description'), values.get('kind'), values.get('amount_cents'),
                values.get('account_id'), values.get('category_id'), values.get('due_day'), values.get('notes',''))
            preview = service.preview(ident, values.get('from_month'), rule, end_month=values.get('end_month'), stop=stop)
            service.change_future(ident, values.get('from_month'), rule, key, preview_token=preview['token'],
                                  end_month=values.get('end_month'), stop=stop)
        elif entity == 'receipts' and command == 'delete' and ident:
            ReceiptService(self.db).remove(ident)
        else:
            raise ValueError('Operação não suportada.')
        return dict(id=op['id'], status='applied', entity=entity, entity_id=ident)
