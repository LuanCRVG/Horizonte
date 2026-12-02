import json
from urllib.error import HTTPError,URLError
import pytest
from horizonte.services.updates import fetch_release,repository,version,MAX_RESPONSE

REPO='exemplo/Horizonte'


def release(tag='v9.0.0'):
    return dict(tag_name=tag,draft=False,prerelease=False,html_url='https://github.com/'+REPO+'/releases/tag/'+tag,
                assets=[dict(name='Horizonte-'+tag[1:]+'-Instalador.exe',state='uploaded',size=100,
                             browser_download_url='https://github.com/'+REPO+'/releases/download/'+tag+'/Horizonte-'+tag[1:]+'-Instalador.exe')])


class Response:
    def __init__(self,data):self.data=data if isinstance(data,bytes) else json.dumps(data).encode()
    def __enter__(self):return self
    def __exit__(self,*_):pass
    def read(self,n):return self.data[:n]


class Opener:
    def __init__(self,data):self.data=data
    def open(self,request,timeout):
        assert timeout==8 and request.full_url=='https://api.github.com/repos/'+REPO+'/releases/latest'
        assert not request.has_header('Authorization')
        if isinstance(self.data,Exception):raise self.data
        return Response(self.data)


def test_stable_installer_notice_and_version_compare():
    result=fetch_release(REPO,current='1.11.0',opener=Opener(release()))
    assert result['available'] and result['url']=='https://github.com/'+REPO+'/releases/tag/v9.0.0'
    assert not fetch_release(REPO,current='9.0.0',opener=Opener(release()))['available']
    assert version('v1.10.0')>version('1.9.0')
    assert repository('https://github.com/exemplo/Horizonte/')==REPO


@pytest.mark.parametrize('value',['file:///x','https://evil.example/x/repo','owner/repo?x=1','../repo','owner/..','user/repo.git/../../other'])
def test_reject_external_update_repository(value):
    with pytest.raises(ValueError):repository(value)


@pytest.mark.parametrize('change',[dict(prerelease=True),dict(draft=True),dict(html_url='https://evil.example'),dict(tag_name='v9.0.0-preview')])
def test_reject_unstable_and_foreign_release(change):
    with pytest.raises(ValueError):fetch_release(REPO,opener=Opener({**release(),**change}))


def test_foreign_installer_is_not_offered_and_404_is_friendly():
    data=release();data['assets'][0]['browser_download_url']='https://evil.example/file.exe'
    assert not fetch_release(REPO,opener=Opener(data))['available']
    result=fetch_release(REPO,opener=Opener(HTTPError('https://api.github.com',404,'Not found',{},None)))
    assert not result['available'] and 'release pública' in result['message']


@pytest.mark.parametrize('data',[b'{',b'x'*(MAX_RESPONSE+1),URLError('offline')],ids=['invalid_json','too_large','offline'])
def test_update_errors_do_not_require_or_send_credentials(data):
    with pytest.raises(ValueError):fetch_release(REPO,opener=Opener(data))
