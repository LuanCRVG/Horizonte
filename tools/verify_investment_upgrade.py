"""Migração entre EXEs em pasta de QA nova, sem acesso aos dados reais."""
from contextlib import closing
from pathlib import Path
from types import CodeType
import os,re,sqlite3,subprocess,time,uuid,zipfile
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__
from horizonte.db import SCHEMA_VERSION
from PyInstaller.archive.readers import CArchiveReader


def main():
    old=ROOT/'dist/1.10.0/Horizonte/Horizonte.exe'
    new=ROOT/'dist'/__version__/'Horizonte/Horizonte.exe'
    data=(ROOT/'.qa'/('investment-upgrade-'+uuid.uuid4().hex[:8])).resolve()
    assert data.is_relative_to((ROOT/'.qa').resolve()) and not data.exists()
    def run(exe,demo=False):
        env=os.environ.copy();env.pop('PYTHONPATH',None);env['QT_QPA_PLATFORM']='offscreen'
        process=subprocess.Popen([str(exe),'--data-dir',str(data),*(['--demo'] if demo else [])],env=env,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline=time.monotonic()+45
            ready=False
            while time.monotonic()<deadline:
                assert process.poll() is None,'O EXE encerrou inesperadamente.'
                path=data/'horizonte.sqlite3'
                if path.is_file():
                    try:
                        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as con:
                            version=con.execute('PRAGMA user_version').fetchone()[0]
                            count=con.execute('SELECT count(*) FROM investment_positions').fetchone()[0]
                            ready=version==(10 if demo else SCHEMA_VERSION) and count==3
                        if ready:break
                    except sqlite3.Error:pass
                time.sleep(.25)
            assert ready,'O EXE nao preparou a base ficticia dentro do prazo.'
            time.sleep(.5)
        finally:
            if process.poll() is None:process.terminate();process.wait(timeout=15)
    def read(path):return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
    run(old,True)
    with closing(read(data/'horizonte.sqlite3')) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==10
        tables=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name<>'settings'")]
        before={t:con.execute('SELECT * FROM "'+t+'" ORDER BY id').fetchall() for t in tables}
        assert len(before['entries'])>=7 and len(before['investment_positions'])==3
    run(new)
    with closing(read(data/'horizonte.sqlite3')) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert con.execute('SELECT count(*) FROM investment_cashflows').fetchone()[0]==0
        for t,rows in before.items():
            after=con.execute('SELECT * FROM "'+t+'" ORDER BY id').fetchall()
            if t=='investment_positions':
                assert [r[:len(rows[0])] for r in after]==rows
                assert all(r[-2:]==(None,None) for r in after)
            else:assert after==rows,t
    snapshots=list((data/'backups').glob('*pre-migracao*'));assert snapshots
    with closing(read(snapshots[-1])) as con:
        assert con.execute('PRAGMA user_version').fetchone()[0]==10
        assert con.execute('SELECT count(*) FROM entries').fetchone()[0]==len(before['entries'])
    archive=CArchiveReader(str(new)).open_embedded_archive('PYZ.pyz')
    assert __version__ in archive.extract('horizonte').co_consts
    for name in ('horizonte.services.investment_trades','horizonte.ui.investment_history','horizonte.ui.investment_trade_dialogs','horizonte.services.local_sync'):
        assert name in archive.toc
    def strings(code):
        for value in code.co_consts:
            if isinstance(value,str):yield value
            elif isinstance(value,CodeType):yield from strings(value)
    for name in archive.toc:
        if name.startswith('horizonte'):
            assert not any(re.search(r'https://chatgpt\.com/c/[0-9a-fA-F-]{36}',value) for value in strings(archive.extract(name)))
    with zipfile.ZipFile(ROOT/'dist'/f'Horizonte-{__version__}-Windows-x64.zip') as package:
        assert package.testzip() is None
        assert not any('dados-importacao' in name or Path(name).suffix.lower() in ('.sqlite3','.sqlite','.db','.apk','.key','.p12') for name in package.namelist())
    print('EXEs 1.10.0 e '+__version__+' abriram; migracao 10 para 11 preservou todas as tabelas anteriores e as posicoes.')
    print('Historico de renda fixa novo vazio; backup v10 conferido; ZIP integro sem dados pessoais. Sincronizacao anterior preservada.')


if __name__=='__main__':main()
