from horizonte.services.planning import PlanningService
import pytest


def test_pending_result_is_separate_from_complete_budget_and_bank_balance(finance,entry):
    f,a,b,income,_=finance
    salary=entry(description='Recebimento de exemplo',kind='income',category_id=income,value=250000,due='2024-01-30',status='pending',paid=None)
    bill=entry(description='Conta pendente de exemplo',value=59333,due='2024-01-30',status='pending',paid=None)
    entry(description='Conta já paga de exemplo',value=64000,due='2024-01-30',paid='2024-01-20')
    entry(account_id=b,value=90000,due='2024-01-30',status='pending',paid=None)
    plan=PlanningService(f)
    data=plan.overview('2024-01-30',scope='30',account_id=a)
    assert (data['income'],data['expense'],data['pending_result'])==(250000,59333,190667)
    assert data['projected']==126667 and data['expense_paid']==64000
    assert data['balance']==36000
    for ident in (bill,salary):
        row=f.entry(ident);f.settle_entry(ident,row['amount_cents'],'2024-01-30',expected_revision=row['revision'])
        data=plan.overview('2024-01-30',scope='30',account_id=a)
        assert data['projected']==126667
    assert data['pending_result']==0 and data['income_paid']==250000


def overview_example(finance,entry):
    f,a,b,income,expense=finance
    ids=[]
    for name,kind,value,day in [('Receita 15','income',200000,15),('Conta 15','expense',170000,15),('Receita 30','income',250000,30),('Conta 30','expense',180000,30)]:
        ids.append(entry(description=name,kind=kind,category_id=income if kind=='income' else expense,value=value,due=f'2024-01-{day:02d}',status='pending',paid=None))
    entry(description='Mês anterior',value=10000,due='2023-12-20',status='pending',paid=None)
    return PlanningService(f),ids


@pytest.mark.parametrize('scope,linked,income,expense,result,count',[
    ('15',False,200000,170000,30000,2),('15',True,200000,170000,30000,2),
    ('30',False,250000,180000,70000,2),('30',True,450000,350000,100000,4),
    ('total',False,450000,350000,100000,4),('total',True,450000,350000,100000,4)])
def test_overview_selection_links_only_when_requested(finance,entry,scope,linked,income,expense,result,count):
    plan,_=overview_example(finance,entry)
    data=plan.overview('2024-01-20',scope=scope,linked=linked)
    assert (data['income'],data['expense'],data['projected'],len(data['rows']))==(income,expense,result,count)
    assert data['balance']==120000 # Apenas informativo; não se mistura com a sobra.
    assert all(r['description']!='Mês anterior' for r in data['rows'])


def test_link_carries_a_first_fortnight_shortfall(finance,entry):
    f,_,_,income,_=finance
    for kind,value,day in [('income',100000,15),('expense',140000,15),('income',200000,30),('expense',180000,30)]:
        entry(kind=kind,category_id=income if kind=='income' else finance[4],value=value,due=f'2024-01-{day:02d}',status='pending',paid=None)
    service=PlanningService(f)
    assert service.overview('2024-01-30',scope='30')['projected']==20000
    assert service.overview('2024-01-30',scope='30',linked=True)['projected']==-20000
    assert service.overview('2024-01-30',scope='total')['projected']==-20000


def test_overview_surplus_does_not_change_on_settlement_or_transfer(finance,entry):
    plan,ids=overview_example(finance,entry);f,a,b,*_=finance
    for ident in ids:
        row=f.entry(ident);f.settle_entry(ident,row['amount_cents'],'2024-01-20',expected_revision=row['revision'])
        assert plan.overview('2024-01-31',scope='15')['projected']==30000
        assert plan.overview('2024-01-31',scope='30')['projected']==70000
        assert plan.overview('2024-01-31',scope='30',linked=True)['projected']==100000
    f.transfer(a,b,5000,'2024-01-20','Transferência de teste','overview-test')
    data=plan.overview('2024-01-31',scope='total',account_id=a)
    assert data['projected']==100000 and data['expense']==0 and data['income']==0


def test_overview_custom_date_is_restricted_to_its_own_half(finance,entry):
    plan,_=overview_example(finance,entry)
    entry(description='Conta dia 20',value=5000,due='2024-01-20',status='pending',paid=None)
    data=plan.overview('2024-01-20')
    assert data['start']=='2024-01-16' and data['cutoff']=='2024-01-20'
    assert data['projected']==-5000 and len(data['rows'])==1
    assert plan.overview('2024-01-20',linked=True)['projected']==25000


@pytest.mark.parametrize('reference,last',[('2024-02-01','2024-02-29'),('2023-02-01','2023-02-28'),('2024-01-01','2024-01-31')])
def test_overview_day30_means_complete_second_half(finance,entry,reference,last):
    entry(value=12345,due=last,status='pending',paid=None)
    data=PlanningService(finance[0]).overview(reference,scope='30')
    assert data['cutoff']==last and data['start']==reference[:8]+'16' and data['projected']==-12345


def test_overview_account_filter_deleted_rows_and_empty_half(finance,entry):
    f,a,b,*_=finance;plan=PlanningService(f)
    removed=entry(value=8888,due='2024-01-15',status='pending',paid=None);f.delete_entry(removed)
    entry(account_id=b,value=9999,due='2024-01-30',status='pending',paid=None)
    assert plan.overview('2024-01-30',scope='30',account_id=a)['projected']==0
    assert plan.overview('2024-01-30',scope='30',account_id=b)['expense']==9999
    assert plan.overview('2024-01-15',scope='15')['projected']==0


def test_income_15_30_bills_and_leftover(finance,entry):
    service,a,b,income,expense = finance
    # Saldo inicial zerado para tornar o exemplo independente de dinheiro anterior.
    service.save_account('Corrente','Corrente',0,'2024-01-01',a)
    service.save_account('Reserva','Poupança',0,'2024-01-01',b)
    entry(kind='income',category_id=income,value=200000,due='2024-01-15',status='pending')
    entry(kind='income',category_id=income,value=200000,due='2024-01-30',status='pending')
    entry(value=120000,due='2024-01-15',status='pending')
    entry(value=75000,due='2024-01-30',status='pending')
    entry(value=10000,due='2024-01-31',status='pending')
    plan = PlanningService(service)
    assert plan.until('2024-01-15')['projected']==80000
    assert plan.until('2024-01-15')['due_on_day']==120000
    assert plan.until('2024-01-30')['projected']==205000
    assert plan.until('2024-01-31')['projected']==195000
    first,second = plan.fortnights(2024,1)
    assert first['remaining']==80000
    assert second['remaining']==115000  # Inclui a conta do dia 31.


def test_paid_is_never_deducted_twice_and_overdue_is_included(finance,entry):
    service,*_ = finance
    entry(value=10000,due='2024-01-05',paid='2024-01-04')
    entry(value=20000,due='2024-01-10',status='pending')
    plan = PlanningService(service).until('2024-02-15')
    assert plan['balance']==110000
    assert plan['expense']==plan['overdue']==20000
    assert plan['projected']==90000


def test_short_february_and_negative_forecast(finance,entry):
    first,second = PlanningService(finance[0]).fortnights(2024,2)
    assert second['end']=='2024-02-29'
    assert PlanningService(finance[0]).fortnights(2023,2)[1]['end']=='2023-02-28'
    entry(value=150000,status='pending')
    assert PlanningService(finance[0]).until('2024-01-15')['projected']==-30000


def test_selecting_current_account_does_not_spend_savings(finance,entry):
    service,a,b,*_ = finance
    entry(value=110000,status='pending')
    plan = PlanningService(service)
    assert plan.until('2024-01-15')['projected']==10000
    assert plan.until('2024-01-15',account_id=a)['projected']==-10000
    assert plan.until('2024-01-15',account_id=b)['expense']==0
    assert plan.fortnights(2024,1,account_id=b)[0]['expense']==0
