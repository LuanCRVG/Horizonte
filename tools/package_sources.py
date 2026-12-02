"""Empacota somente os fontes auditados da edição pública."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from horizonte import __version__
from tools.prepare_public import audit,source_files


def main():
    audit()
    target=ROOT/'dist'/f'Horizonte-{__version__}-Fontes.zip'
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target,'w',ZIP_DEFLATED) as archive:
        for path in [*source_files(),ROOT/'PUBLIC-MANIFEST.json']:
            archive.write(path,Path(f'Horizonte-{__version__}-fontes')/path.relative_to(ROOT))
    print(target)


if __name__=='__main__':main()
