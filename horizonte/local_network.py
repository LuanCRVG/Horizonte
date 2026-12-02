"""Servidor TLS local e temporário. Nada é exposto ao abrir o Horizonte."""
from datetime import datetime, timedelta, timezone
import base64
import ctypes
from ctypes import wintypes
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import tempfile
import threading
import time
import uuid

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from horizonte.db import Database
from horizonte.services.backup import BackupService
from horizonte.services.local_sync import LocalSyncService, encode
from horizonte.services.receipts import ReceiptService

MAX_REQUEST = 24 * 1024 * 1024


def private_address(value):
    try:
        address = ipaddress.ip_address(value)
        return address.version == 4 and any(address in ipaddress.ip_network(n) for n in
            ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16', '127.0.0.0/8'))
    except ValueError:
        return False


def _protect(data, decrypt=False):
    if os.name != 'nt':
        return data  # Somente os testes usam outra plataforma.
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, output = Blob(len(data), buffer), Blob()
    crypt = ctypes.windll.crypt32
    if decrypt:
        ok = crypt.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output))
    else:
        ok = crypt.CryptProtectData(ctypes.byref(source), 'Horizonte TLS local', None, None, None, 1, ctypes.byref(output))
    if not ok:
        raise OSError('Não foi possível proteger a conexão com sua conta do Windows.')
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(output.data)


def tls_identity(folder):
    folder = Path(folder) / 'conexao-local'
    folder.mkdir(parents=True, exist_ok=True)
    identity = folder / 'identidade.json'
    if identity.exists():
        stored = json.loads(identity.read_text(encoding='utf-8'))
        certificate = x509.load_pem_x509_certificate(stored['certificate'].encode())
        key_bytes = _protect(base64.b64decode(stored['key']), decrypt=True)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Horizonte local')])
        today = datetime.now(timezone.utc)
        certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                       .public_key(key.public_key()).serial_number(x509.random_serial_number())
                       .not_valid_before(today - timedelta(days=1)).not_valid_after(today + timedelta(days=3650))
                       .sign(key, hashes.SHA256()))
        key_bytes = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption())
        stored = dict(certificate=certificate.public_bytes(serialization.Encoding.PEM).decode(),
                      key=base64.b64encode(_protect(key_bytes)).decode())
        temporary = identity.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        temporary.write_text(encode(stored), encoding='utf-8')
        temporary.replace(identity)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    paths = []
    try:
        for content in (certificate.public_bytes(serialization.Encoding.PEM), key_bytes):
            with tempfile.NamedTemporaryFile(dir=folder, suffix='.tmp', delete=False) as output:
                paths.append(Path(output.name))
                output.write(content)
        context.load_cert_chain(str(paths[0]), str(paths[1]))
    finally:
        for path in paths:
            path.unlink(missing_ok=True)
    return context, certificate.fingerprint(hashes.SHA256()).hex()


class LocalSyncServer:
    def __init__(self, database_path, *, host='0.0.0.0', port=47832, lifetime=900):
        self.database_path = Path(database_path)
        self.deadline = time.monotonic() + lifetime
        self.pair_deadline = time.monotonic() + 300
        self.pair_token = secrets.token_urlsafe(32)
        self.pair_used = False
        self.lock = threading.Lock()
        self.changed = threading.Event()
        self.status = 'Conexão aberta. Toque em Sincronizar agora no celular.'
        self.failed_attempts = 0
        context, self.fingerprint = tls_identity(self.database_path.parent)
        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = 'Horizonte'
            sys_version = ''

            def log_message(self, *args):
                pass  # Sem tokens, endereços, descrições ou valores nos logs.

            def setup(self):
                self.request.settimeout(30)
                super().setup()

            def respond(self, status, value, mime='application/json'):
                content = value if isinstance(value, bytes) else encode(value).encode()
                self.send_response(status)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(content)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(content)

            def do_GET(self):
                self.respond(405, dict(error='Use o Horizonte Android para conectar.'))

            def do_POST(self):
                if not private_address(self.client_address[0]) or time.monotonic() > owner.deadline:
                    self.respond(403, dict(error='Conexão encerrada. Abra novamente no computador.'))
                    return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= MAX_REQUEST or self.headers.get('Transfer-Encoding') or self.headers.get('Content-Type') != 'application/json':
                        raise ValueError('Pedido inválido ou muito grande. Sincronize menos imagens por vez.')
                    raw = self.rfile.read(length)
                    if len(raw) != length:
                        raise ValueError('A conexão foi interrompida. Tente novamente.')
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError('Pedido inválido.')
                    if self.path not in ('/v1/pair', '/v1/sync', '/v1/receipt'):
                        self.respond(404, dict(error='Operação indisponível.'))
                        return
                    if not owner.lock.acquire(blocking=False):
                        self.respond(409, dict(error='Outra sincronização está em andamento. Aguarde.'))
                        return
                    db = None
                    try:
                        db = Database(owner.database_path)
                        service = LocalSyncService(db)
                        if self.path == '/v1/pair':
                            if (owner.pair_used or time.monotonic() > owner.pair_deadline or owner.failed_attempts >= 10 or
                                not hmac.compare_digest(str(data.get('code', '')), owner.pair_token)):
                                owner.failed_attempts += 1
                                raise PermissionError('QR Code expirado ou inválido. Abra uma nova conexão no computador.')
                            result = service.pair(data.get('device_key'), data.get('name'))
                            owner.pair_used = True
                            owner.status = 'Celular vinculado. Aguardando sincronização.'
                            owner.changed.set()
                        else:
                            auth = self.headers.get('Authorization', '')
                            device_id = service.authenticate(data.get('device_key'), auth[7:] if auth.startswith('Bearer ') else '')
                            if self.path == '/v1/receipt':
                                ident = data.get('receipt_id')
                                if type(ident) is not int:
                                    raise ValueError('Imagem inválida.')
                                receipt = ReceiptService(db).get(ident)
                                if service.entry(receipt['entry_id']) is None:
                                    raise ValueError('O lançamento foi excluído.')
                                self.respond(200, receipt['content'], receipt['media_type'])
                                return
                            operations = data.get('operations')
                            if operations and isinstance(operations, list) and len(operations) <= 100:
                                backup = BackupService(db)
                                backup.create(reason='pre-sincronizacao', folder=backup.local_folder)
                            result = service.synchronize(device_id, data.get('database_id'), operations, data.get('reference'))
                            applied = sum(r['status'] == 'applied' for r in result['results'])
                            owner.status = f'Sincronização concluída às {datetime.now():%H:%M}. {applied} alteração(ões) recebida(s).'
                            owner.changed.set()
                        self.respond(200, result)
                    finally:
                        if db is not None:
                            db.close()
                        owner.lock.release()
                except PermissionError as exc:
                    self.respond(401, dict(error=str(exc)))
                except (ValueError, TypeError, KeyError, OverflowError):
                    self.respond(400, dict(error='Não foi possível sincronizar. Confira o vínculo e os dados; suas alterações permanecem no celular.'))
                except Exception:
                    # Erros internos não revelam dados financeiros ao cliente.
                    try:
                        self.respond(500, dict(error='Não foi possível concluir. Preserve suas alterações e tente novamente.'))
                    except OSError:
                        pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def get_request(self):
                sock, address = super().get_request()
                sock.settimeout(8)
                try:
                    return context.wrap_socket(sock, server_side=True), address
                except BaseException:
                    sock.close()
                    raise

            def handle_error(self, request, client_address):
                pass

        try:
            self.server = Server((host, port), Handler)
        except OSError:
            if port == 0:
                raise
            self.server = Server((host, 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs=dict(poll_interval=0.2), daemon=True)
        self.thread.start()

    def pairing_code(self, address):
        if not private_address(address) or address.startswith('127.'):
            raise ValueError('Escolha o endereço da sua rede local.')
        return encode(dict(protocol=1, host=address, port=self.port, fingerprint=self.fingerprint, code=self.pair_token))

    def close(self):
        self.deadline = 0
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        # Uma gravação já iniciada conclui antes de permitir restauração/limpeza.
        with self.lock:
            pass
