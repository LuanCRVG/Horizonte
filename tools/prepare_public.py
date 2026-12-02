"""Exporta uma árvore Windows revisável; nunca copia a pasta de trabalho inteira."""
from pathlib import Path
import hashlib,json,re,shutil,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__

DOCS=('INSTALACAO.txt','PRIMEIROS_PASSOS.txt','TERCEIROS.md','INVESTIMENTOS.md','PUBLICACAO.md')
TOOLS=('build_windows.py','build_installer.py','verify_design.py','verify_investment_upgrade.py','prepare_public.py','package_sources.py')
ROOT_FILES=('.gitignore','.gitattributes','main.py','pyproject.toml','requirements.txt','requirements-dev.txt')
DENIED_SUFFIXES={'.sqlite3','.sqlite','.db','.bak','.exe','.apk','.p12','.pfx','.key','.jks','.keystore'}


def privacy_findings(folder):
    folder=Path(folder);findings=[]
    patterns={
        'link pessoal de conversa':r'https://chatgpt\.com/c/[0-9a-fA-F-]{36}',
        'credencial aparente':r'(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|AIza[A-Za-z0-9_-]{25,})',
        'chave privada':r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
        'pasta pessoal absoluta':r'[A-Za-z]:[/\\]+Users[/\\]+(?!Public\b|Default\b|USUARIO\b)[A-Za-z0-9_. -]+[/\\]',
    }
    for path in sorted(folder.rglob('*')):
        if not path.is_file() or '.git' in path.relative_to(folder).parts:continue
        rel=path.relative_to(folder).as_posix()
        if path.is_symlink() or path.suffix.lower() in DENIED_SUFFIXES or any(part in ('dados-importacao','backups','comprovantes','attachments','.codex','.agents','.qa','.venv','dist','build') for part in path.relative_to(folder).parts):
            findings.append((rel,'arquivo privado/proibido'));continue
        if path.suffix.lower()=='.ico':continue
        try:content=path.read_text(encoding='utf-8-sig')
        except UnicodeError:findings.append((rel,'arquivo binário não permitido'));continue
        if rel.startswith('packaging/licenses/'):continue
        for name,pattern in patterns.items():
            if re.search(pattern,content):findings.append((rel,name))
        for email in re.findall(r'[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',content):
            domain=email.rsplit('@',1)[1].lower()
            if domain not in ('example.com','example.invalid','exemplo.com','users.noreply.github.com') and not domain.endswith('.example'):
                findings.append((rel,'endereço de e-mail a revisar'));break
    return findings


def export(source=ROOT,target=None):
    source=Path(source).resolve();target=Path(target or source/'publicacao/Horizonte').resolve()
    if not target.is_relative_to(source/'publicacao') or target==source:raise ValueError('Destino público deve ficar dentro de publicacao/.')
    relative=[Path(name) for name in ROOT_FILES]
    for folder in ('horizonte','tests'):
        relative.extend(p.relative_to(source) for p in (source/folder).rglob('*.py') if '__pycache__' not in p.parts)
    relative.append(Path('tests/fixtures/surplus.json'))  # Apenas casos aritméticos fictícios revisados.
    relative.extend(Path('tools')/name for name in TOOLS)
    relative.extend(Path('docs')/name for name in DOCS)
    relative.extend((Path('packaging/horizonte.iss'),Path('packaging/horizonte.ico'),Path('packaging/public/README.md')))
    relative.extend(p.relative_to(source) for p in (source/'packaging/licenses').rglob('*.txt'))
    # Arquivos extras já existentes são recusados, nunca apagados automaticamente.
    allowed={p.as_posix() for p in relative}|{'README.md','PUBLIC-MANIFEST.json'}
    if target.exists():
        extras=[p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file() and '.git' not in p.relative_to(target).parts and p.relative_to(target).as_posix() not in allowed]
        if extras:raise ValueError('A pasta pública contém arquivos extras; revise antes de continuar: '+', '.join(extras[:8]))
    target.mkdir(parents=True,exist_ok=True)
    for rel in relative:
        path=source/rel
        if not path.is_file() or path.is_symlink():raise ValueError('Fonte obrigatória ausente ou indireta: '+rel.as_posix())
        destination=target/rel
        if destination.is_symlink() or not destination.resolve().is_relative_to(target):raise ValueError('Destino indireto recusado: '+rel.as_posix())
        destination.parent.mkdir(parents=True,exist_ok=True)
        if path.suffix.lower()=='.ico':shutil.copyfile(path,destination)
        else:destination.write_text(path.read_text(encoding='utf-8-sig'),encoding='utf-8',newline='\n')
    (target/'README.md').write_text((source/'packaging/public/README.md').read_text(encoding='utf-8'),encoding='utf-8',newline='\n')
    findings=privacy_findings(target)
    if findings:raise ValueError('Publicação interrompida para revisão: '+json.dumps(findings,ensure_ascii=False))
    manifest={p.relative_to(target).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(target.rglob('*')) if p.is_file() and '.git' not in p.relative_to(target).parts and p.name!='PUBLIC-MANIFEST.json'}
    (target/'PUBLIC-MANIFEST.json').write_text(json.dumps({'version':__version__,'files':manifest},ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    return target,len(manifest)


if __name__=='__main__':
    target,count=export();print(str(target));print(str(count)+' arquivos públicos revisados; sem dados financeiros, importações privadas ou histórico Git anterior.')
