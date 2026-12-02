import csv
import pytest
from horizonte.exporting import export_csv
from horizonte.services.budgets import BudgetService
from horizonte.services.reports import ReportFilters,ReportService


def test_budget_paid_date_pending_due_and_no_transfer(finance,entry):
    f,a,b,inc,exp=finance;budgets=BudgetService(f.db)
    budgets.save('2024-01-01',exp,20000);budgets.save('2024-01-01',exp,20000)
    entry(value=10000);entry(value=5000,status='pending',paid=None)
    entry(value=8000,due='2024-01-31',paid='2024-02-02')
    f.transfer(a,b,90000,'2024-01-05','Transferência','budget-transfer')
    row=budgets.list('2024-01-01')[0]
    assert (row['limit_cents'],row['actual'],row['pending'],row['remaining'],row['after_pending'])==(20000,10000,5000,10000,5000)
    assert budgets.list('2024-02-01')==[]
    budgets.remove('2024-01-01',exp)
    assert len(f.entries('2024-01-01','2024-01-31',basis='due'))==3


def test_report_totals_filters_and_csv_are_same_snapshot(finance,entry,tmp_path):
    f,a,b,inc,exp=finance
    first=entry(value=10000,description='Água & luz')
    entry(value=15000,status='pending',paid=None,due='2024-01-30')
    entry(kind='income',category_id=inc,value=90000)
    entry(kind='income',category_id=inc,value=20000,status='pending',paid=None,due='2024-01-30')
    service=ReportService(f.db);report=service.build(ReportFilters('2024-01-01','2024-01-31'))
    assert report.totals==dict(income_paid=90000,expense_paid=10000,income_pending=20000,expense_pending=15000,result=80000,planned_result=85000)
    assert report.monthly[0]['expense_pending']==15000
    assert len(report.balances)==31
    filtered=service.build(ReportFilters('2024-01-01','2024-01-31',category_id=exp,status='pending',account_id=a))
    assert len(filtered.rows)==1 and filtered.totals['expense_pending']==15000
    f.delete_entry(first)
    target=tmp_path/'report.csv';export_csv(report,target)
    with target.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream,delimiter=';'))
    assert len(rows)==4 and any(r['Descrição']=='Água & luz' for r in rows)
    assert sum(int(r['Pendente (R$)'].replace(',','')) for r in rows if r['Tipo']=='Despesa')==15000


def test_due_filter_and_formula_safe_csv(finance,entry,tmp_path):
    f=finance[0];entry(due='2024-01-31',paid='2024-02-02',description='=1+1',notes='linha 1;\nlinha 2')
    service=ReportService(f.db)
    assert service.build(ReportFilters('2024-01-01','2024-01-31')).totals['expense_paid']==0
    report=service.build(ReportFilters('2024-01-01','2024-01-31',basis='due'))
    assert report.totals['expense_paid']==10000
    target=tmp_path/'safe.csv';export_csv(report,target)
    with target.open(encoding='utf-8-sig',newline='') as stream:row=list(csv.DictReader(stream,delimiter=';'))[0]
    assert row['Descrição']=="'=1+1" and row['Observações']=='linha 1;\nlinha 2'


def test_pdf_contains_exact_filtered_totals_and_portuguese(finance,entry,tmp_path):
    from pypdf import PdfReader
    from horizonte.exporting import export_pdf
    entry(description='Água & luz',value=125050,status='pending',paid=None)
    report=ReportService(finance[0].db).build(ReportFilters('2024-01-01','2024-01-31'))
    target=tmp_path/'report.pdf';export_pdf(report,target)
    reader=PdfReader(target)
    text='\n'.join(p.extract_text() for p in reader.pages)
    assert 'Água & luz' in text and '1.250,50' in text
    assert 'não substitui um backup' in text
    assert all('Página' in p.extract_text() for p in reader.pages)


def test_failed_export_preserves_existing_file_and_cleans_temporary(finance,entry,tmp_path,monkeypatch):
    import horizonte.exporting as module
    entry();report=ReportService(finance[0].db).build(ReportFilters('2024-01-01','2024-01-31'))
    target=tmp_path/'saved.csv';target.write_bytes(b'original')
    def fail(*_):raise OSError('simulated destination failure')
    monkeypatch.setattr(module.os,'replace',fail)
    with pytest.raises(OSError):export_csv(report,target)
    assert target.read_bytes()==b'original'
    assert not list(tmp_path.glob('*.partial'))
