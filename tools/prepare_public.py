"""Audita a edição pública independente; não importa o projeto pessoal."""
from pathlib import Path
import hashlib,json,re,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__
from horizonte.edition import PUBLIC_EDITION

DENIED_SUFFIXES={'.sqlite3','.sqlite','.db','.bak','.exe','.apk','.p12','.pfx','.key','.jks','.keystore'}


def privacy_findings(folder, files=None):
    folder=Path(folder);findings=[]
    patterns={
        'link pessoal de conversa':r'https://chatgpt\.com/c/[0-9a-fA-F-]{36}',
        'credencial aparente':r'(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|AIza[A-Za-z0-9_-]{25,})',
        'chave privada':r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
        'pasta pessoal absoluta':r'[A-Za-z]:[/\\]+Users[/\\]+(?!Public\b|Default\b|USUARIO\b)[A-Za-z0-9_. -]+[/\\]',
    }
    for path in sorted(files if files is not None else folder.rglob('*')):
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


def source_files(folder=ROOT):
    folder=Path(folder).resolve()
    result=subprocess.run(['git','-C',str(folder),'ls-files','-z','--cached','--others','--exclude-standard'],check=True,capture_output=True)
    files=[]
    for name in result.stdout.decode('utf-8').split('\0'):
        if not name or name=='PUBLIC-MANIFEST.json':continue
        path=folder/name
        if path.exists():
            if path.is_symlink() or not path.resolve().is_relative_to(folder):raise ValueError('Fonte indireta recusada: '+name)
            files.append(path)
    return sorted(set(files))


def audit(folder=ROOT):
    folder=Path(folder).resolve();assert PUBLIC_EDITION
    files=source_files(folder)
    findings=privacy_findings(folder,files)
    if findings:raise ValueError('Publicação interrompida: '+json.dumps(findings,ensure_ascii=False))
    retired=('horizonte/ui/local_sync.py','horizonte/services/local_sync.py','horizonte/services/mobile_management.py','horizonte/local_network.py','horizonte/network_addresses.py')
    if any((folder/name).exists() for name in retired):raise ValueError('Integração com celular não permitida nesta edição.')
    for path in files:
        if path.is_relative_to(folder/'horizonte') and path.suffix=='.py':
            content=path.read_text(encoding='utf-8')
            if re.search(r'(?i)radar|chatgpt|local_sync|mobile_management|local_network|network_addresses',content):
                raise ValueError('Integração pessoal encontrada: '+path.relative_to(folder).as_posix())
    manifest={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    (folder/'PUBLIC-MANIFEST.json').write_text(json.dumps({'version':__version__,'edition':'public-windows','files':manifest},ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    return len(files)


if __name__=='__main__':print(str(audit())+' fontes públicos auditados; manifesto atualizado.')
