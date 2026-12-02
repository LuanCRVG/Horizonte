"""Compila o instalador offline; o compilador é usado apenas no desenvolvimento."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--compiler',type=Path,help='Caminho de ISCC.exe, Inno Setup 6.7+')
    args=parser.parse_args()
    compiler=args.compiler or shutil.which('ISCC.exe')
    if not compiler:
        raise SystemExit('Informe --compiler com o caminho do ISCC.exe oficial do Inno Setup.')
    source=ROOT/'dist'/__version__/'Horizonte'
    if not (source/'Horizonte.exe').is_file():
        raise SystemExit('Execute tools/build_windows.py antes de compilar o instalador.')
    subprocess.run([str(compiler),'/Qp',f'/DMyAppVersion={__version__}',f'/DMySourceDir={source}',str(ROOT/'packaging/horizonte.iss')],check=True,cwd=ROOT)
    print(ROOT/'dist'/f'Horizonte-{__version__}-Instalador.exe')


if __name__=='__main__':main()
