"""Consulta pública de releases; não baixa/executa instaladores nem envia o banco."""
import json,re
from urllib.error import HTTPError,URLError
from urllib.request import Request,build_opener
from horizonte import __version__
from horizonte.services.investment_quotes import NoRedirect

DEFAULT_REPOSITORY='LuanCRVG/Horizonte'
MAX_RESPONSE=524288


def repository(value):
    if not isinstance(value,str):raise ValueError('Informe o repositório como usuario/projeto.')
    value=value.strip().removeprefix('https://github.com/').rstrip('/')
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}',value) or value.split('/')[1] in ('.','..'):
        raise ValueError('Use usuario/projeto ou https://github.com/usuario/projeto, sem parâmetros.')
    return value


def version(value):
    if not isinstance(value,str) or len(value)>32 or not re.fullmatch(r'v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)',value):raise ValueError('Versão de release inválida.')
    return tuple(int(v) for v in value.removeprefix('v').split('.'))


def fetch_release(repo,*,current=__version__,opener=None):
    repo=repository(repo);opener=opener or build_opener(NoRedirect())
    request=Request('https://api.github.com/repos/'+repo+'/releases/latest',headers={'Accept':'application/vnd.github+json','User-Agent':'Horizonte/'+__version__})
    try:
        with opener.open(request,timeout=8) as response:raw=response.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:raise ValueError('A resposta de atualização ultrapassou o limite.')
        data=json.loads(raw)
    except HTTPError as exc:
        if exc.code==404:return dict(available=False,message='Ainda não há uma release pública estável nesse repositório.')
        raise ValueError('O GitHub não respondeu à consulta. Tente novamente mais tarde.') from None
    except (URLError,OSError,UnicodeError,json.JSONDecodeError):raise ValueError('Não foi possível verificar atualizações. Confira a internet e tente novamente.') from None
    if not isinstance(data,dict) or data.get('draft') is not False or data.get('prerelease') is not False:raise ValueError('O GitHub não retornou uma release estável válida.')
    tag=data.get('tag_name');latest=version(tag);html='https://github.com/'+repo+'/releases/tag/'+tag
    if data.get('html_url')!=html:raise ValueError('O endereço da atualização não corresponde ao repositório configurado.')
    release_version=tag.removeprefix('v');name='Horizonte-'+release_version+'-Instalador.exe'
    assets=data.get('assets',[])
    if not isinstance(assets,list):raise ValueError('Lista de arquivos de atualização inválida.')
    expected='https://github.com/'+repo+'/releases/download/'+tag+'/'+name
    installer=next((a for a in assets if isinstance(a,dict) and a.get('name')==name and a.get('browser_download_url')==expected and a.get('state')=='uploaded' and type(a.get('size')) is int and 0<a['size']<2147483648),None)
    if latest<=version(current):return dict(available=False,message='Você está na versão mais recente disponível.',version=release_version)
    if installer is None:return dict(available=False,message='Existe uma versão mais recente, mas o instalador Windows ainda não foi publicado.',version=release_version)
    return dict(available=True,version=release_version,url=html,message='Horizonte '+release_version+' disponível. Confira as novidades e baixe o instalador na página oficial.')
