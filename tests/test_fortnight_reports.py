import csv
from datetime import date
import pytest
from horizonte.services.fortnight_reports import FortnightReportService
from horizonte.services.planning import PlanningService
from horizonte.fortnight_exporting import export_csv,export_pdf


def zero_balance(finance):
    f,a,b,*_=finance
    f.save_account('Corrente','Corrente',0,'2024-01-01',a)
    f.save_account('Reserva','Poupança',0,'2024-01-01',b)


def test_exports_distinguish_pending_leftover_from_paid_and_complete_result(finance,entry,tmp_path):
    from pypdf import PdfReader
    f,a,_,income,_=finance
    entry(kind='income',category_id=income,value=250000,due='2024-01-30',status='pending',paid=None)
    entry(value=59333,due='2024-01-30',status='pending',paid=None)
    entry(value=64000,due='2024-01-30',paid='2024-01-20')
    report=FortnightReportService(f.db).build('2024-01-01',account_id=a,selected=2)
    assert report.pending_result==190667 and report.result==126667
    pdf=tmp_path/'pendencias.pdf';csv_path=pdf.with_suffix('.csv')
    export_pdf(report,pdf);export_csv(report,csv_path)
    text='\n'.join(p.extract_text() for p in PdfReader(pdf).pages)
    assert 'Sobra após as pendências' in text and '1.906,67' in text
    assert 'Resultado completo da 2ª quinzena' in text and '1.266,67' in text
    with csv_path.open(encoding='utf-8-sig',newline='') as stream:
        totals={r['Descrição']:r['Valor (R$)'] for r in csv.DictReader(stream,delimiter=';') if r['Seção']=='Total da seleção'}
    assert totals[report.pending_result_label]=='1906,67'
    assert totals[report.result_label]=='1266,67'


def test_two_fortnights_itemized_totals_and_cumulative_leftover(finance,entry):
    f,a,_,income,_=finance;zero_balance(finance)
    ids=[entry(description='Salário 15',kind='income',category_id=income,value=200000,due='2024-01-15',status='pending',paid=None),
        entry(description='Salário 30',kind='income',category_id=income,value=200000,due='2024-01-30',status='pending',paid=None),
        entry(description='Contas dia 15',value=120000,due='2024-01-15',status='pending',paid=None),
        entry(description='Contas dia 30',value=75000,due='2024-01-30',status='pending',paid=None),
        entry(description='Conta dia 31',value=10000,due='2024-01-31',status='pending',paid=None)]
    report=FortnightReportService(f.db).build('2024-01-01',account_id=a)
    first,second=report.sections
    assert {r['id'] for r in report.rows}==set(ids)
    assert first.totals['expense_pending']==120000 and first.projected==80000
    assert second.totals['expense_pending']==85000 and second.projected==195000
    assert report.totals['payable_until_end']==205000
    assert report.totals['receivable_until_end']==400000
    assert report.totals['projected']==195000 # Não soma as sobras acumuladas.
    assert all(s.projected==PlanningService(f).until(s.end,account_id=a)['projected'] for s in report.sections)


def test_paid_entries_and_transfers_are_not_deducted_twice(finance,entry):
    f,a,b,income,_=finance
    entry(value=10000,due='2024-01-15',paid='2024-01-05')
    entry(value=20000,due='2024-01-15',status='pending',paid=None)
    entry(kind='income',category_id=income,value=50000,due='2024-01-15',paid='2024-01-06')
    f.transfer(a,b,30000,'2024-01-07','Reserva','fortnight-transfer')
    report=FortnightReportService(f.db).build('2024-01-01',account_id=a)
    first=report.sections[0]
    assert first.balance==110000 and first.projected==90000
    assert first.totals['expense_paid']==10000 and first.totals['income_paid']==50000
    assert len(first.rows)==3 and report.totals['payable_until_end']==20000


def test_second_only_discriminates_first_and_older_pending_without_duplicates(finance,entry):
    f,a,b,income,_=finance
    older=entry(value=5000,due='2023-12-20',status='pending',paid=None)
    first=entry(value=10000,due='2024-01-15',status='pending',paid=None)
    second=entry(value=20000,due='2024-01-30',status='pending',paid=None)
    entry(value=99999,due='2024-01-30',account_id=b,status='pending',paid=None)
    s=FortnightReportService(f.db)
    report=s.build('2024-01-01',account_id=a,selected=2)
    assert [r['id'] for r in report.rows]==[second]
    assert {r['id'] for r in report.carried}=={older,first}
    assert report.totals['expense_pending']==20000
    assert report.totals['carried_expense']==15000
    assert report.totals['payable_until_end']==35000
    assert report.totals['projected']==65000
    assert report.totals['projected']==s.build('2024-01-01',account_id=a).totals['projected']


@pytest.mark.parametrize('reference,last',[('2024-02-01','2024-02-29'),('2023-02-01','2023-02-28'),('2024-04-01','2024-04-30')])
def test_calendar_boundaries(finance,reference,last):
    report=FortnightReportService(finance[0].db).build(reference)
    assert report.sections[0].end==reference[:8]+'15'
    assert report.sections[1].start==reference[:8]+'16' and report.sections[1].end==last


@pytest.mark.parametrize('selected',[-1,3,True,'1'])
def test_invalid_selection(finance,selected):
    with pytest.raises(ValueError):FortnightReportService(finance[0].db).build('2024-01-01',selected=selected)


def test_snapshot_csv_contains_unique_rows_totals_and_literal_text(finance,entry,tmp_path):
    f=finance[0]
    first=entry(description='=Conta & água',value=10000,due='2024-01-15',status='pending',paid=None,notes='linha 1;\nlinha 2')
    entry(description='Luz',value=20000,due='2024-01-30',status='pending',paid=None)
    report=FortnightReportService(f.db).build('2024-01-01')
    f.delete_entry(first)
    path=tmp_path/'quinzenas.csv';export_csv(report,path)
    with path.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream,delimiter=';'))
    details=[r for r in rows if r['Seção']=='Lançamento']
    assert len(details)==2 and details[0]['Descrição']=="'=Conta & água"
    assert details[0]['Observações']=='linha 1;\nlinha 2'
    totals={r['Descrição']:r['Valor (R$)'] for r in rows if r['Seção']=='Total da seleção'}
    assert totals['Total a pagar até o fim, com anteriores']=='300,00'
    assert totals['Saldo acumulado previsto']=='900,00'


def test_pdf_discriminates_each_fortnight_and_totals(finance,entry,tmp_path):
    from pypdf import PdfReader
    f,_,_,income,_=finance;zero_balance(finance)
    entry(description='Recebimento quinze',kind='income',category_id=income,value=200000,due='2024-01-15',status='pending',paid=None)
    entry(description='Recebimento trinta',kind='income',category_id=income,value=200000,due='2024-01-30',status='pending',paid=None)
    entry(description='Água & luz',value=120000,due='2024-01-15',status='pending',paid=None)
    entry(description='Conta fim do mês',value=85000,due='2024-01-31',status='pending',paid=None)
    report=FortnightReportService(f.db).build('2024-01-01')
    path=tmp_path/'quinzenas.pdf';export_pdf(report,path)
    reader=PdfReader(path);text='\n'.join(p.extract_text() for p in reader.pages)
    for value in ('1ª quinzena','2ª quinzena','Água & luz','2.050,00','800,00','1.950,00','Pendências anteriores','Cálculo da sobra'):
        assert value in text,value
    assert len(reader.pages)>=2 and all('Página ' in p.extract_text() for p in reader.pages)


def test_recurring_future_generated_and_negative_projection(finance):
    from horizonte.services.recurrences import RecurrenceService,month,month_add,due_date
    f,a,_,income,expense=finance;start=month(date.today().isoformat())
    RecurrenceService(f.db).create(dict(description='Conta mensal',kind='expense',value=150000,account_id=a,category_id=expense,due=due_date(start,15),status='pending',paid=None,request_key='report-recurrence'),15,'report-recurrence')
    later=month_add(start,14)
    first=FortnightReportService(f.db).build(later,account_id=a,selected=1)
    second=FortnightReportService(f.db).build(later,account_id=a,selected=1)
    assert len(first.rows)==1 and first.totals['projected']==second.totals['projected']<0


def test_long_pdf_keeps_all_lines_and_repeats_table_headers(finance,entry,tmp_path):
    from pypdf import PdfReader
    for index in range(60):entry(description=f'Item de conferência {index:03d}',value=10001,due='2024-01-15' if index<30 else '2024-01-30',status='pending',paid=None)
    report=FortnightReportService(finance[0].db).build('2024-01-01')
    path=tmp_path/'long.pdf';export_pdf(report,path)
    pages=[p.extract_text() for p in PdfReader(path).pages]
    text='\n'.join(pages)
    assert len(pages)>2
    for index in range(60):assert text.count(f'Item de conferência {index:03d}')==1
    assert all('Vencimento' in text for text in pages if 'Item de conferência' in text)
    assert report.totals['payable_until_end']==600060


def independent_example(finance,entry):
    f,a,b,income,_=finance;zero_balance(finance)
    first_income=entry(description='Receita da primeira',kind='income',category_id=income,value=200000,due='2024-01-15',status='pending',paid=None)
    first_expense=entry(description='Conta da primeira',value=170000,due='2024-01-15',status='pending',paid=None)
    entry(description='Receita da segunda',kind='income',category_id=income,value=250000,due='2024-01-30',status='pending',paid=None)
    entry(description='Conta da segunda',value=180000,due='2024-01-30',status='pending',paid=None)
    entry(description='Pendência de outro mês',value=2000,due='2023-12-20',status='pending',paid=None)
    entry(description='Conta de outra conta bancária',account_id=b,value=999999,due='2024-01-15',status='pending',paid=None)
    return f,a,first_income,first_expense


@pytest.mark.parametrize('selection,receivable,payable,result',[(1,200000,170000,30000),(2,250000,180000,70000),(0,450000,352000,98000)])
def test_selected_fortnight_is_independent_and_total_keeps_accumulation(finance,entry,selection,receivable,payable,result):
    f,a,*_=independent_example(finance,entry)
    snapshot=FortnightReportService(f.db).build('2024-01-01',account_id=a,selected=selection)
    assert (snapshot.receivable,snapshot.payable,snapshot.result)==(receivable,payable,result)
    assert snapshot.cumulative==(selection==0)
    assert 'acumulado' in snapshot.scope if selection==0 else 'separado' in snapshot.scope


def test_settlement_does_not_change_independent_surplus(finance,entry):
    f,a,income,expense=independent_example(finance,entry);reports=FortnightReportService(f.db)
    for ident,value in [(income,200000),(expense,170000)]:
        f.settle_entry(ident,value,'2024-01-20',expected_revision=f.entry(ident)['revision'])
        assert reports.build('2024-01-01',account_id=a,selected=1).result==30000
        assert reports.build('2024-01-01',account_id=a,selected=2).result==70000
    assert reports.build('2024-01-01',account_id=a,selected=1).payable==0
    assert reports.build('2024-01-01',account_id=a,selected=1).receivable==0
    assert reports.build('2024-01-01',account_id=a).result==98000


def test_empty_and_negative_period_do_not_use_opening_or_other_period(finance,entry):
    f,a,_,income,_=finance
    entry(kind='income',category_id=income,value=300000,due='2024-01-15',status='pending',paid=None)
    reports=FortnightReportService(f.db)
    assert reports.build('2024-01-01',account_id=a,selected=2).result==0
    entry(value=50000,due='2024-01-30',status='pending',paid=None)
    negative=reports.build('2024-01-01',account_id=a,selected=2)
    assert negative.result==-50000 and negative.result_label=='Resultado completo da 2ª quinzena'
    assert reports.build('2024-01-01',account_id=a,selected=1).result==300000


@pytest.mark.parametrize('selected,expected',[(1,'300,00'),(2,'700,00'),(0,'980,00')])
def test_exports_follow_selected_mode_and_do_not_mix_other_period(finance,entry,tmp_path,selected,expected):
    from pypdf import PdfReader
    f,a,*_=independent_example(finance,entry)
    snapshot=FortnightReportService(f.db).build('2024-01-01',account_id=a,selected=selected)
    pdf=tmp_path/f'mode-{selected}.pdf';csv_path=pdf.with_suffix('.csv')
    export_pdf(snapshot,pdf);export_csv(snapshot,csv_path)
    text='\n'.join(p.extract_text() for p in PdfReader(pdf).pages)
    assert snapshot.result_label in text and expected in text
    with csv_path.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream,delimiter=';'))
    total=next(r for r in rows if r['Seção']=='Total da seleção' and r['Descrição']==snapshot.result_label)
    assert total['Valor (R$)']==expected
    if selected:
        assert 'Pendência de outro mês' not in text and not any(r['Seção']=='Anterior à seleção' for r in rows)
        assert ('Conta da segunda' if selected==1 else 'Conta da primeira') not in text
        assert not any('Saldo acumulado até' in r['Descrição'] for r in rows)
    else:assert 'Pendência de outro mês' in text and 'Saldo acumulado' in text
