from contextlib import closing
from io import BytesIO
from pathlib import Path
import hashlib
import sqlite3
import pytest
from PIL import Image
from horizonte.db import APP_ID,Database,MIGRATIONS,SCHEMA_VERSION
from horizonte.exporting import export_csv,export_pdf
from horizonte.services.backup import BackupService,validate_backup
from horizonte.services.finance import FinanceService
from horizonte.services.receipts import ReceiptService,prepare_image,validate_image,oriented_image
from horizonte.services.reports import ReportFilters,ReportService
from horizonte.services.reset import ResetService


@pytest.fixture
def photo(tmp_path):
    target=tmp_path/'comprovante.png';Image.new('RGB',(300,500),'white').save(target);return target


def report(f,**changes):
    values=dict(start='2024-01-01',end='2024-01-31',kind='expense',status='paid');values.update(changes)
    return ReportService(f.db).build(ReportFilters(**values))


def test_optional_copy_duplicate_and_original_not_required(finance,entry,photo):
    f=finance[0];ident=entry();service=ReceiptService(f.db)
    original=photo.read_bytes();before=dict(f.entry(ident));balance=[dict(r) for r in f.balances()]
    image=prepare_image(photo);assert service.add(ident,[image,image])==1
    assert service.add(ident,[image])==0
    photo.unlink()
    assert service.get(service.list(ident)[0]['id'])['content']==original
    assert dict(f.entry(ident))==before and [dict(r) for r in f.balances()]==balance
    snapshot=report(f);assert len(ReceiptService(f.db).collect(snapshot.rows))==1


@pytest.mark.parametrize('kind,status,deleted',[('expense','pending',False),('income','paid',False),('expense','paid',True)])
def test_only_paid_existing_expense_accepts_images(finance,entry,photo,kind,status,deleted):
    f,_,_,income,expense=finance
    ident=entry(kind=kind,category_id=income if kind=='income' else expense,status=status,paid='2024-01-10' if status=='paid' else None)
    if deleted:f.delete_entry(ident)
    with pytest.raises(ValueError):ReceiptService(f.db).add(ident,[prepare_image(photo)])
    assert not ReceiptService(f.db).list(ident)


@pytest.mark.parametrize('data',[b'',b'nao e imagem',b'\x89PNG\r\n\x1a\n'])
def test_invalid_image_rejected(data):
    with pytest.raises(ValueError):validate_image(data)


def test_image_size_limit_and_orientation(photo,monkeypatch):
    import horizonte.services.receipts as module
    monkeypatch.setattr(module,'MAX_BYTES',8)
    with pytest.raises(ValueError,match='15 MB'):prepare_image(photo)
    monkeypatch.setattr(module,'MAX_BYTES',15*1024*1024);monkeypatch.setattr(module,'MAX_PIXELS',1)
    with pytest.raises(ValueError,match='megapixels'):prepare_image(photo)
    source=Image.new('RGB',(80,40),'red');exif=source.getexif();exif[274]=6;stream=BytesIO();source.save(stream,'JPEG',exif=exif)
    assert oriented_image(stream.getvalue()).size==(40,80)


def test_report_filters_totals_dates_and_multiple_photos(finance,entry,photo,tmp_path):
    f=finance[0];service=ReceiptService(f.db);first=entry(value=12345);second=entry(value=5000)
    entry(status='pending',paid=None,value=9000)
    entry(kind='income',category_id=finance[3],value=80000)
    outside=entry(paid='2024-02-01',due='2024-01-20',value=7000)
    service.add(first,[prepare_image(photo)])
    another=tmp_path/'outra.jpg';Image.new('RGB',(100,150),'blue').save(another);service.add(first,[prepare_image(another)])
    service.add(outside,[prepare_image(photo)])
    all_rows=report(f);with_photo=report(f,receipts='with');without=report(f,receipts='without')
    assert {r['id'] for r in all_rows.rows}=={first,second}
    assert all_rows.totals['expense_paid']==17345
    assert [r['id'] for r in with_photo.rows]==[first] and with_photo.totals['expense_paid']==12345
    assert [r['id'] for r in without.rows]==[second] and without.totals['expense_paid']==5000
    assert len(service.collect(with_photo.rows))==2
    due=report(f,basis='due',receipts='with');assert outside in {r['id'] for r in due.rows}
    target=tmp_path/'relatorio.csv';export_csv(with_photo,target)
    assert 'Comprovantes (imagens)' in target.read_text(encoding='utf-8-sig')
    f.delete_entry(first);assert not report(f,receipts='with').rows


def test_stale_attachment_report_requires_regeneration(finance,entry,photo):
    f=finance[0];ident=entry();service=ReceiptService(f.db);before=report(f)
    service.add(ident,[prepare_image(photo)])
    with pytest.raises(ValueError,match='novamente'):service.collect(before.rows)
    current=report(f);service.remove(service.list(ident)[0]['id'])
    with pytest.raises(ValueError,match='novamente'):service.collect(current.rows)


def test_attachment_batch_is_atomic_and_count_limit(finance,entry,photo,monkeypatch):
    from horizonte.services.receipts import ReceiptImage
    import horizonte.services.receipts as module
    f=finance[0];ident=entry();service=ReceiptService(f.db);image=prepare_image(photo)
    bad=ReceiptImage('ruim.png','image/png',image.content,'0'*64)
    with pytest.raises(ValueError):service.add(ident,[image,bad])
    assert not service.list(ident)
    monkeypatch.setattr(module,'MAX_FILES',0)
    with pytest.raises(ValueError,match='20 imagens'):service.add(ident,[image])
    assert not service.list(ident)


def test_pdf_long_captions_stay_on_same_page_as_photo(finance,entry,photo,tmp_path):
    from pypdf import PdfReader
    from horizonte.services.receipts import ReceiptImage
    f=finance[0];ident=entry(description='Descrição muito longa com acentuação '*4)
    image=prepare_image(photo);image=ReceiptImage('nome-do-comprovante-'*8+'.png',image.media_type,image.content,image.sha256)
    receipts=ReceiptService(f.db);receipts.add(ident,[image]);snapshot=report(f)
    target=tmp_path/'legendas.pdf';export_pdf(snapshot,target,receipts=receipts.collect(snapshot.rows))
    pages=[p for p in PdfReader(target).pages if len(p.images)]
    assert len(pages)==1 and 'Comprovante 1 de 1' in pages[0].extract_text()


def test_receipts_belong_only_to_selected_installment(finance,photo):
    from horizonte.services.recurrences import RecurrenceService
    f,a,_,_,category=finance
    values=dict(description='Compra teste',kind='expense',value=10000,account_id=a,category_id=category,due='2024-01-10',status='paid',paid='2024-01-10',notes='',request_key='first-installment-photo')
    RecurrenceService(f.db).create_installments(values,3,'total','installment-photos')
    entries=f.db.conn.execute('SELECT id FROM entries ORDER BY installment_number').fetchall()
    service=ReceiptService(f.db);service.add(entries[0]['id'],[prepare_image(photo)])
    assert len(service.list(entries[0]['id']))==1
    assert all(not service.list(r['id']) for r in entries[1:])


def test_pdf_embeds_only_selected_receipts_and_can_omit_images(finance,entry,photo,tmp_path):
    from pypdf import PdfReader
    f=finance[0];first=entry(description='Aluguel com comprovante',value=135000)
    service=ReceiptService(f.db);service.add(first,[prepare_image(photo)])
    outside=entry(description='Fora do filtro',paid='2024-02-01');service.add(outside,[prepare_image(photo)])
    snapshot=report(f,receipts='with');documents=service.collect(snapshot.rows)
    path=tmp_path/'com-fotos.pdf';export_pdf(snapshot,path,receipts=documents)
    reader=PdfReader(path);text='\n'.join(p.extract_text() for p in reader.pages)
    assert sum(len(p.images) for p in reader.pages)==1
    assert 'Comprovante 1 de 1' in text and '1.350,00' in text and 'Fora do filtro' not in text
    assert all('Página' in p.extract_text() for p in reader.pages)
    export_pdf(snapshot,tmp_path/'sem-imagens.pdf')
    assert sum(len(p.images) for p in PdfReader(tmp_path/'sem-imagens.pdf').pages)==0


def test_backup_reset_restore_and_bad_checksum(finance,entry,photo):
    f=finance[0];ident=entry();service=ReceiptService(f.db);service.add(ident,[prepare_image(photo)])
    original=dict(service.get(service.list(ident)[0]['id']));backup=BackupService(f.db);saved=backup.create()
    assert validate_backup(saved)['version']==SCHEMA_VERSION
    ResetService(f.db,backup).reset();assert not f.db.conn.execute('SELECT 1 FROM receipts').fetchone()
    backup.restore(saved);assert dict(service.get(original['id']))==original
    with closing(sqlite3.connect(saved)) as con:con.execute("UPDATE receipts SET sha256=?",('0'*64,));con.commit()
    with pytest.raises(ValueError,match='comprovante'):validate_backup(saved)


def test_migrate_v5_and_restore_preserve_financial_data(tmp_path):
    path=tmp_path/'old/horizonte.sqlite3';path.parent.mkdir()
    with closing(sqlite3.connect(path)) as con:
        for version in range(1,6):con.executescript(MIGRATIONS[version])
        con.execute(f'PRAGMA application_id={APP_ID}');con.execute('PRAGMA user_version=5')
        con.execute("INSERT INTO accounts(name,kind,opening_cents,reference_date) VALUES ('Teste','Corrente',10000,'2024-01-01')")
        con.execute("INSERT INTO categories(name,kind,icon_key,color) VALUES ('Saúde','expense','pill','#16A34A')")
        con.execute("INSERT INTO entries(request_key,description,kind,amount_cents,account_id,category_id,due_date,status,paid_date) VALUES ('legacy','Teste','expense',2500,1,1,'2024-01-10','paid','2024-01-10')");con.commit()
    db=Database(path)
    try:
        f=FinanceService(db);prior=next((path.parent/'backups').glob('horizonte-pre-migracao-*.sqlite3'))
        assert validate_backup(prior)['version']==5
        assert f.entry(1)['amount_cents']==2500 and f.categories()[0]['icon_key']=='pill'
        assert f.balances()[0]['balance']==7500 and not ReceiptService(db).list(1)
        BackupService(db).restore(prior)
        assert db.conn.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert f.entry(1)['amount_cents']==2500
    finally:db.close()
