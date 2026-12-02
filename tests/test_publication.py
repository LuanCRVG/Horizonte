from pathlib import Path
from tools.prepare_public import privacy_findings


def test_public_distribution_has_no_mobile_server_or_radar_entrypoints():
    import importlib.util
    from horizonte.services.investments import InvestmentService
    for name in ('horizonte.local_network','horizonte.network_addresses','horizonte.ui.local_sync',
                 'horizonte.services.local_sync','horizonte.services.mobile_management'):
        assert importlib.util.find_spec(name) is None
    assert not hasattr(InvestmentService,'import_positions')


def test_publication_guard_rejects_private_assets_and_fingerprints(tmp_path):
    (tmp_path/'dados.sqlite3').write_bytes(b'dados ficticios')
    email='pessoa'+'@'+'dominio.invalid'
    chat='https://chatgpt.com/c/'+'00000000-'+'0000-'*3+'000000000000'
    (tmp_path/'private.md').write_text('Contato '+email+'\n'+chat,encoding='utf-8')
    findings=privacy_findings(tmp_path)
    assert ('dados.sqlite3','arquivo privado/proibido') in findings
    assert ('private.md','link pessoal de conversa') in findings
    assert ('private.md','endereço de e-mail a revisar') in findings


def test_publication_guard_allows_fictional_examples_and_required_licenses(tmp_path):
    (tmp_path/'README.md').write_text('Exemplo: pessoa@example.com',encoding='utf-8')
    (tmp_path/'packaging/licenses').mkdir(parents=True)
    (tmp_path/'packaging/licenses/library.txt').write_text('Copyright '+'maintainer'+'@'+'biblioteca.invalid',encoding='utf-8')
    assert not privacy_findings(tmp_path)
