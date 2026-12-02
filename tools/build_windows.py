"""Gera a distribuição Windows usando o mesmo Python do ambiente virtual."""
from pathlib import Path
from importlib import metadata
import argparse
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--clean',action='store_true',help='Limpar caches do PyInstaller antes de compilar.')
    args=parser.parse_args()
    if sys.platform != 'win32':
        raise SystemExit('Gere o executável Windows em uma máquina Windows.')
    os.chdir(ROOT)
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'  # Só para gerar o ícone no build.
    from PySide6.QtWidgets import QApplication
    from horizonte.ui.icons import icon
    from horizonte import __version__
    app = QApplication([])
    icon_file = ROOT / 'packaging' / 'horizonte.ico'
    if not icon().pixmap(256,256).save(str(icon_file), 'ICO'):
        raise SystemExit('Não foi possível gerar o ícone.')
    # Ferramentas instaladas podem adicionar DLLs de mesmo nome ao PATH.
    # Usa apenas o Python do build e bibliotecas do Windows na resolução.
    build_env = os.environ.copy()
    windows = Path(os.environ.get('WINDIR', 'C:/Windows'))
    build_env['PATH'] = os.pathsep.join([
        str(Path(sys.executable).parent), sys.base_prefix,
        str(windows / 'System32'), str(windows),
    ])
    subprocess.run([
        sys.executable, '-m', 'PyInstaller', '--noconfirm', *(['--clean'] if args.clean else []), '--windowed',
        '--onedir', '--name', 'Horizonte', '--icon', str(icon_file),
        '--distpath',str(ROOT / 'dist' / __version__),
        '--collect-data','reportlab',
        '--exclude-module', 'PySide6.QtQml', '--exclude-module', 'PySide6.QtQuick',
        '--exclude-module', 'PySide6.QtWebEngineCore', '--exclude-module', 'PySide6.QtWebEngineWidgets',
        '--exclude-module', 'cryptography', '--exclude-module', 'qrcode',
        '--exclude-module', 'cffi', '--exclude-module', 'pycparser',
        '--exclude-module', 'pytest', '--specpath', 'build', 'main.py',
    ], check=True, env=build_env)
    destination = ROOT / 'dist' / __version__ / 'Horizonte'
    licenses = destination / 'licencas'
    licenses.mkdir(exist_ok=True)
    for source in (ROOT / 'packaging' / 'licenses').glob('*.txt'):
        shutil.copy2(source, licenses / source.name)
    for package in ('PySide6', 'PySide6_Essentials', 'shiboken6','reportlab','pillow','charset-normalizer',):
        distribution = metadata.distribution(package)
        for file in distribution.files or []:
            if 'licenses' in file.parts:
                source = Path(distribution.locate_file(file))
                if source.is_file():
                    target = licenses / package / Path(*file.parts[file.parts.index('licenses') + 1:])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
            elif any('license' in part.lower() or 'copying' in part.lower() for part in file.parts):
                source=Path(distribution.locate_file(file))
                if source.is_file():
                    target=licenses/package/source.name
                    target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    if python_license.exists():
        shutil.copy2(python_license, licenses / 'PYTHON-LICENSE.txt')
    shutil.copy2(ROOT / 'docs' / 'TERCEIROS.md', licenses / 'LEIA-ME.md')
    shutil.copy2(ROOT / 'docs' / 'PRIMEIROS_PASSOS.txt', destination / 'LEIA-ME.txt')
    archive = ROOT / 'dist' / f'Horizonte-{__version__}-Windows-x64.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as output:
        for file in destination.rglob('*'):
            if file.is_file():
                output.write(file, file.relative_to(destination.parent))
    print('Executável:', destination / 'Horizonte.exe')
    print('Pacote completo:', archive)


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    main()
