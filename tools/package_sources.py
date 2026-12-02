"""Cria um arquivo só com fontes, documentação e recursos da etapa entregue."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__


def main():
    target = ROOT / 'dist' / f'Horizonte-{__version__}-Fontes.zip'
    target.parent.mkdir(exist_ok=True)
    files = [ROOT / name for name in ('.gitignore','README.md','main.py','pyproject.toml','requirements.txt','requirements-dev.txt')]
    for folder in ('horizonte','tests','tools','docs','packaging'):
        files.extend(p for p in (ROOT / folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in ('.py','.md','.txt','.png','.ico','.iss','.gs','.json','.cjs'))
    files.extend(p for p in (ROOT/'android').rglob('*') if p.is_file()
                 and not any(part in ('.gradle','build','.signing') for part in p.relative_to(ROOT/'android').parts)
                 and p.name not in ('local.properties','signing.properties')
                 and p.suffix in ('.java','.xml','.gradle','.properties','.js','.cjs','.css','.html','.md','.txt','.png'))
    with ZipFile(target, 'w', ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, Path(f'Horizonte-{__version__}-fontes') / path.relative_to(ROOT))
    print(target)


if __name__ == '__main__':
    main()
