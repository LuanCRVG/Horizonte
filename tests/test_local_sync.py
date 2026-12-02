import base64
from datetime import date
from io import BytesIO
import json
import sqlite3
import ssl
import urllib.error
import urllib.request
import uuid

import pytest
from PIL import Image

from horizonte.db import APP_ID, Database, MIGRATIONS, SCHEMA_VERSION
from horizonte.local_network import LocalSyncServer, private_address, tls_identity
from horizonte.services.backup import BackupService
from horizonte.services.local_sync import LocalSyncService, digest
from horizonte.services.recurrences import month_add
from horizonte.services.reset import ResetService


@pytest.fixture
def sync(finance):
    service = LocalSyncService(finance[0].db)
    credential = service.pair(str(uuid.uuid4()), 'Celular fictício')
    device = service.authenticate(credential['device_key'], credential['token'])
    return service, device, credential


def operation(finance, **changes):
    value = dict(description='Conta fictícia', kind='expense', amount_cents=9900,
                 account_id=finance[1], category_id=finance[4], due_date=date.today().isoformat(),
                 status='pending', paid_date=None, notes='')
    value.update(changes)
    return dict(id=str(uuid.uuid4()), action='create', values=value)


def send(sync, *ops):
    service, device, credential = sync
    return service.synchronize(device, credential['database_id'], list(ops))


def test_bidirectional_snapshot_idempotency_and_same_id_changed_payload(sync, finance, entry):
    original = entry()
    op = operation(finance)
    result = send(sync, op)
    ident = result['results'][0]['entry_id']
    assert {r['id'] for r in result['snapshot']['entries']} == {original, ident}
    before = finance[0].db.conn.execute('SELECT count(*) FROM entries').fetchone()[0]
    assert send(sync, op)['results'] == result['results']
    assert finance[0].db.conn.execute('SELECT count(*) FROM entries').fetchone()[0] == before
    modified = dict(op, values=dict(op['values'], amount_cents=8800))
    assert send(sync, modified)['results'][0]['status'] == 'error'
    assert finance[0].entry(ident)['amount_cents'] == 9900


def test_conflict_preserves_both_versions_and_explicit_retry(sync, finance, entry):
    ident = entry(status='pending', paid=None)
    service = sync[0]
    old = service.entry(ident)
    local = operation(finance, description='Alteração no celular')
    local.update(action='update', target=ident, base_version=old['_version'])
    finance[0].settle_entry(ident, 11200, date.today().isoformat(), expected_revision=old['revision'])
    result = send(sync, local)['results'][0]
    assert result['status'] == 'conflict' and result['current']['amount_cents'] == 11200
    assert finance[0].entry(ident)['status'] == 'paid'
    # Só a escolha explícita com a nova versão pode substituir o dado concorrente.
    local.update(id=str(uuid.uuid4()), base_version=result['current']['_version'])
    assert send(sync, local)['results'][0]['status'] == 'applied'
    assert finance[0].entry(ident)['description'] == 'Alteração no celular'


def test_deleted_on_pc_is_conflict_and_does_not_resurrect(sync, finance, entry):
    ident = entry(status='pending', paid=None)
    version = sync[0].entry(ident)['_version']
    finance[0].delete_entry(ident)
    op = operation(finance)
    op.update(action='update', target=ident, base_version=version)
    result = send(sync, op)
    assert result['results'][0]['status'] == 'conflict'
    assert result['results'][0]['current'] is None
    assert not result['snapshot']['entries']


@pytest.mark.parametrize('repeat,count,basis,total', [('monthly', None, None, 9900), ('installments', 3, 'total', 9900), ('installments', 3, 'each', 29700)])
def test_mobile_recurrences_and_installments_use_existing_services(sync, finance, repeat, count, basis, total):
    op = operation(finance, due_date=month_add(date.today().replace(day=1).isoformat(), 1)[:8]+'15')
    op.update(repeat=repeat, count=count, basis=basis)
    result = send(sync, op)
    assert result['results'][0]['status'] == 'applied'
    entries = result['snapshot']['entries']
    if repeat == 'installments':
        assert len(entries) == 3 and sum(e['amount_cents'] for e in entries) == total
    else:
        assert all(e['amount_cents'] == total and e['due_date'].endswith('-15') for e in entries)
    assert send(sync, op)['results'] == result['results']


def test_paid_receipt_new_entry_reference_and_image_dedup(sync, finance):
    op = operation(finance, status='paid', paid_date=date.today().isoformat())
    image = BytesIO(); Image.new('RGB', (24, 24), 'white').save(image, 'PNG')
    receipt = dict(id=str(uuid.uuid4()), action='receipt', target='new:'+op['id'],
                   filename='comprovante.png', content=base64.b64encode(image.getvalue()).decode())
    result = send(sync, op, receipt)
    assert all(r['status'] == 'applied' for r in result['results'])
    assert len(result['snapshot']['receipts']) == 1
    receipt['id'] = str(uuid.uuid4())
    assert len(send(sync, receipt)['snapshot']['receipts']) == 1
    assert 'content' not in result['snapshot']['receipts'][0]


def test_errors_rollback_one_operation_not_valid_neighbors(sync, finance):
    first = operation(finance)
    broken = operation(finance, category_id=999999)
    third = operation(finance, amount_cents=12345)
    result = send(sync, first, broken, third)
    assert [r['status'] for r in result['results']] == ['applied', 'error', 'applied']
    assert len(result['snapshot']['entries']) == 2
    assert finance[0].db.conn.execute('SELECT count(*) FROM sync_operations').fetchone()[0] == 2


def test_revoke_repair_reset_and_restore_invalidate_old_clients(sync, finance):
    service, device, credential = sync
    service.revoke(device)
    with pytest.raises(PermissionError):
        service.authenticate(credential['device_key'], credential['token'])
    renewed = service.pair(credential['device_key'], 'Mesmo aparelho')
    with pytest.raises(PermissionError):
        service.authenticate(credential['device_key'], credential['token'])
    device = service.authenticate(renewed['device_key'], renewed['token'])
    backup = BackupService(finance[0].db)
    saved = backup.create()
    backup.restore(saved)
    assert service.database_id() != renewed['database_id']
    with pytest.raises(PermissionError):
        service.authenticate(renewed['device_key'], renewed['token'])
    service.pair(credential['device_key'], 'Novo vínculo')
    ResetService(finance[0].db, backup).reset()
    assert service.database_id() != renewed['database_id']
    assert not service.devices()


def test_different_database_rejected_before_any_write(sync, finance):
    with pytest.raises(ValueError, match='outro banco'):
        sync[0].synchronize(sync[1], str(uuid.uuid4()), [operation(finance)])
    assert not finance[0].db.conn.execute('SELECT 1 FROM entries').fetchone()


def test_v6_migration_has_backup_and_preserves_financial_rows(tmp_path):
    path = tmp_path / 'old.sqlite3'
    with sqlite3.connect(path) as con:
        for version in range(1, 7):
            con.executescript(MIGRATIONS[version])
        con.execute(f'PRAGMA application_id={APP_ID}')
        con.execute('PRAGMA user_version=6')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Conta teste','Corrente',12345,'2024-01-01')")
    db = Database(path)
    try:
        assert db.conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        assert db.conn.execute('SELECT opening_cents FROM accounts').fetchone()[0] == 12345
        assert list((tmp_path/'backups').glob('*.sqlite3'))
    finally:
        db.close()


def test_tls_identity_survives_restart_and_private_key_is_not_plaintext(tmp_path):
    _, first = tls_identity(tmp_path)
    _, second = tls_identity(tmp_path)
    assert first == second
    identity = (tmp_path/'conexao-local'/'identidade.json').read_text()
    assert 'PRIVATE KEY' not in identity
    assert not list((tmp_path/'conexao-local').glob('*.tmp'))


def test_sync_backup_retention_preserves_migration_safety_copy(finance):
    backup=BackupService(finance[0].db)
    finance[0].db.set_setting('backup_retention','2')
    safety=backup.create(reason='pre-migracao')
    snapshots=[backup.create(reason='pre-sincronizacao') for _ in range(3)]
    assert safety.is_file()
    assert sum(p.is_file() for p in snapshots)==2


def test_tls_http_pair_auth_sync_revocation_and_lifetime(finance):
    server = LocalSyncServer(finance[0].db.path, host='127.0.0.1', port=0)
    context = ssl.create_default_context()
    # O cliente de teste confere o pin antes de transmitir qualquer token.
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    import socket, hashlib
    with socket.create_connection(('127.0.0.1', server.port)) as sock:
        with context.wrap_socket(sock) as secure:
            assert hashlib.sha256(secure.getpeercert(binary_form=True)).hexdigest() == server.fingerprint
    def request(path, payload, token=None):
        req = urllib.request.Request(f'https://127.0.0.1:{server.port}/v1/{path}', json.dumps(payload).encode(),
            {'Content-Type':'application/json', **({'Authorization':'Bearer '+token} if token else {})})
        return json.load(urllib.request.urlopen(req, context=context, timeout=10))
    try:
        with pytest.raises(urllib.error.HTTPError) as failure:
            request('pair', dict(code='wrong', device_key=str(uuid.uuid4()), name='Teste'))
        assert failure.value.code == 401
        paired = request('pair', dict(code=server.pair_token, device_key=str(uuid.uuid4()), name='Teste local'))
        with pytest.raises(urllib.error.HTTPError):
            request('pair', dict(code=server.pair_token, device_key=str(uuid.uuid4()), name='Intruso'))
        payload = dict(device_key=paired['device_key'], database_id=paired['database_id'], operations=[operation(finance)])
        result = request('sync', payload, paired['token'])
        assert result['results'][0]['status'] == 'applied'
        assert list((finance[0].db.path.parent/'backups').glob('*pre-sincronizacao*'))
        assert server.changed.is_set()
        assert LocalSyncService(finance[0].db).snapshot()['entries'][0]['amount_cents'] == 9900
        server.deadline = 0
        with pytest.raises(urllib.error.HTTPError) as failure:
            request('sync', payload, paired['token'])
        assert failure.value.code == 403
    finally:
        server.close()
    assert not server.thread.is_alive()
    assert not list((finance[0].db.path.parent/'conexao-local').glob('*.tmp'))


@pytest.mark.parametrize('address,expected', [('192.168.1.2',True),('10.0.0.1',True),('172.20.1.2',True),('8.8.8.8',False),('0.0.0.0',False),('::1',False),('not-an-ip',False)])
def test_only_local_ipv4_addresses(address, expected):
    assert private_address(address) is expected
