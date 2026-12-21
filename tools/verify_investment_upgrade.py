"""Confere a edição pública e a atualização em base fictícia isolada."""
from contextlib import closing
from pathlib import Path
from types import CodeType
import argparse,hashlib,os,re,sqlite3,subprocess,sys,time,uuid,zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__
from horizonte.db import SCHEMA_VERSION
from PyInstaller.archive.readers import CArchiveReader

RETIRED=('horizonte.local_network','horizonte.network_addresses','horizonte.ui.local_sync','horizonte.services.local_sync','horizonte.services.mobile_management')


def strings(code):
    for value in code.co_consts:
        if isinstance(value,str):yield value
        elif isinstance(value,CodeType):yield from strings(value)


def verify_archive(exe):
    archive=CArchiveReader(str(exe)).open_embedded_archive('PYZ.pyz')
    assert __version__ in archive.extract('horizonte').co_consts
    for name in RETIRED:assert name not in archive.toc,name
    for prefix in ('cryptography','qrcode','cffi','pycparser'):
        assert not any(name==prefix or name.startswith(prefix+'.') for name in archive.toc),prefix
    for name in ('horizonte.services.fixed_income','horizonte.services.investment_trades','horizonte.ui.investment_history','horizonte.ui.portfolio_charts'):
        assert name in archive.toc,name
    for name in archive.toc:
        if name.startswith('horizonte'):
            assert not any(re.search(r'(?i)radar|chatgpt|sincronizar|horizonte no celular',value) for value in strings(archive.extract(name))),name
    with zipfile.ZipFile(ROOT/'dist'/f'Horizonte-{__version__}-Windows-x64.zip') as package:
        assert package.testzip() is None
        assert not any('dados-importacao' in name or Path(name).suffix.lower() in ('.sqlite3','.sqlite','.db','.apk','.key','.p12') for name in package.namelist())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--previous-exe',type=Path,required=True);args=parser.parse_args()
    old=args.previous_exe.resolve();new=ROOT/'dist'/__version__/'Horizonte/Horizonte.exe'
    assert old.is_file() and new.is_file()
    data=(ROOT/'.qa'/('public-upgrade-'+uuid.uuid4().hex[:8])).resolve()
    assert data.is_relative_to((ROOT/'.qa').resolve()) and not data.exists()
    def read():return sqlite3.connect((data/'horizonte.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)
    def run(exe):
        env=os.environ.copy();env.pop('PYTHONPATH',None);env['QT_QPA_PLATFORM']='offscreen'
        process=subprocess.Popen([str(exe),'--data-dir',str(data),'--demo'],env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline=time.monotonic()+45;ready=False
            while time.monotonic()<deadline:
                assert process.poll() is None,'O EXE encerrou inesperadamente.'
                if (data/'horizonte.sqlite3').is_file():
                    try:
                        with closing(read()) as con:
                            ready=con.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION and con.execute('SELECT count(*) FROM investment_positions').fetchone()[0]==3
                        if ready:break
                    except sqlite3.Error:pass
                time.sleep(.25)
            assert ready,'O EXE não preparou os exemplos.'
            time.sleep(4)
            assert process.poll() is None
        finally:
            if process.poll() is None:process.terminate();process.wait(timeout=15)
    def snapshot():
        with closing(read()) as con:
            assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            tables=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name<>'settings'")]
            return {t:con.execute('SELECT * FROM "'+t+'" ORDER BY rowid').fetchall() for t in tables}
    run(old);before=snapshot();assert len(before['entries'])>=7 and len(before['investment_positions'])==3
    run(new);after=snapshot();assert after==before,'Dados fictícios alterados pela atualização.'
    verify_archive(new)
    print('Atualização da versão anterior para '+__version__+': todas as tabelas financeiras preservadas; esquema v11 sem nova migração.')
    print('EXE/ZIP sem Radar, servidor móvel ou suas dependências. Recursos financeiros e gráficos presentes; ZIP íntegro e sem dados pessoais.')


if __name__=='__main__':main()
