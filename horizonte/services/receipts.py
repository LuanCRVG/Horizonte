"""Imagens locais de comprovantes. O banco guarda a cópia original, não um caminho."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import hashlib
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES=15*1024*1024
MAX_PIXELS=40_000_000
MAX_FILES=20
MIMES={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp'}


def validate_image(content):
    if not isinstance(content,bytes) or not 0<len(content)<=MAX_BYTES:
        raise ValueError('Cada imagem deve ter até 15 MB.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as img:
                if img.format not in MIMES or getattr(img,'n_frames',1)!=1:
                    raise ValueError('Use uma imagem JPG, PNG ou WebP sem animação.')
                if img.width*img.height>MAX_PIXELS:
                    raise ValueError('A imagem é muito grande. Use até 40 megapixels.')
                mime=MIMES[img.format];img.verify()
            with Image.open(BytesIO(content)) as img:img.load()
        return mime
    except (OSError,UnidentifiedImageError,Image.DecompressionBombError,Image.DecompressionBombWarning) as exc:
        raise ValueError('Não foi possível ler a imagem. Escolha um JPG, PNG ou WebP válido.') from exc


@dataclass(frozen=True)
class ReceiptImage:
    filename:str
    media_type:str
    content:bytes
    sha256:str


def prepare_image(path):
    path=Path(path)
    if path.stat().st_size>MAX_BYTES:raise ValueError('Cada imagem deve ter até 15 MB.')
    # Leitura limitada também se o arquivo mudar após stat.
    with path.open('rb') as stream:content=stream.read(MAX_BYTES+1)
    return ReceiptImage(path.name[:180],validate_image(content),content,hashlib.sha256(content).hexdigest())


def oriented_image(content):
    with Image.open(BytesIO(content)) as img:
        image=ImageOps.exif_transpose(img)
        if 'A' in image.getbands() or 'transparency' in image.info:
            rgba=image.convert('RGBA');paper=Image.new('RGB',image.size,'white');paper.paste(rgba,mask=rgba.getchannel('A'));return paper
        return image.convert('RGB')


class ReceiptService:
    def __init__(self,db):self.db=db

    def list(self,entry_id):
        return self.db.conn.execute('SELECT id,entry_id,filename,media_type,sha256,length(content) size,created_at FROM receipts WHERE entry_id=? ORDER BY id',(entry_id,)).fetchall()

    def get(self,ident):
        row=self.db.conn.execute('SELECT * FROM receipts WHERE id=?',(ident,)).fetchone()
        if row is None:raise ValueError('Este comprovante não está mais disponível. Atualize a lista.')
        return row

    def add(self,entry_id,images):
        from horizonte.services.finance import FinanceService
        with self.db.transaction() as con:
            entry=FinanceService(self.db).entry(entry_id)
            if entry['kind']!='expense' or entry['status']!='paid':
                raise ValueError('Anexe comprovantes a uma conta a pagar que já foi paga.')
            hashes={r['sha256'] for r in self.list(entry_id)}
            fresh={img.sha256:img for img in images if img.sha256 not in hashes}
            if len(hashes)+len(fresh)>MAX_FILES:raise ValueError('Cada conta pode ter até 20 imagens de comprovantes.')
            for img in fresh.values():
                if validate_image(img.content)!=img.media_type or hashlib.sha256(img.content).hexdigest()!=img.sha256:
                    raise ValueError('Imagem inconsistente. Escolha o arquivo novamente.')
                con.execute('INSERT INTO receipts(entry_id,filename,media_type,content,sha256) VALUES (?,?,?,?,?)',
                            (entry_id,img.filename,img.media_type,img.content,img.sha256))
            return len(fresh)

    def remove(self,ident):
        with self.db.transaction() as con:
            self.get(ident);con.execute('DELETE FROM receipts WHERE id=?',(ident,))

    def collect(self,rows):
        """Confere a fotografia antes de exportar; nenhuma imagem externa é relida."""
        result=[];total=0
        with self.db.transaction():
            for row in rows:
                expected=row.get('receipts',())
                current=tuple((r['id'],r['sha256']) for r in self.list(row['id']))
                if current!=tuple((r['id'],r['sha256']) for r in expected):
                    raise ValueError('Os comprovantes mudaram. Gere o relatório novamente antes de exportar.')
                for meta in expected:
                    image=dict(self.get(meta['id']));total+=len(image['content'])
                    if total>200*1024*1024:raise ValueError('As imagens deste relatório ultrapassam 200 MB. Escolha um período menor.')
                    result.append((row,image))
        return tuple(result)
