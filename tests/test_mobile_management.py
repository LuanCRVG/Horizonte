from datetime import date
import uuid

from horizonte.challenge_rules import Plan
from horizonte.services.challenges import ChallengeService
from horizonte.services.recurrences import month_add
from test_local_sync import sync, send, operation


def command(entity, action='save', target=None, **values):
    return dict(id=str(uuid.uuid4()), action='manage', entity=entity, command=action, target=target, values=values)


def test_offline_related_accounts_categories_entry_budget_and_replay(sync, finance):
    account=command('accounts',name='Nova conta',kind='Corrente',opening_cents=0,reference_date='2024-01-01')
    category=command('categories',name='Treino',kind='expense',icon_key='bench_press',color='#2563EB')
    bank,cat='new:'+account['id'],'new:'+category['id']
    entry=operation(finance,account_id=bank,category_id=cat)
    budget=command('budgets',month=date.today().replace(day=1).isoformat(),category_id=cat,limit_cents=50000)
    result=send(sync,account,category,entry,budget)
    assert all(r['status']=='applied' for r in result['results'])
    assert result['snapshot']['budgets'][0]['limit_cents']==50000
    assert send(sync,account,category,entry,budget)['results']==result['results']
    assert len(sync[0].db.conn.execute("SELECT * FROM entries WHERE description='Conta fictícia'").fetchall())==1


def test_conflicting_category_edit_does_not_overwrite_desktop(sync,finance):
    ident=finance[4]
    current=next(r for r in sync[0].snapshot()['categories'] if r['id']==ident)
    op=command('categories',target=ident,name='Celular',kind='expense',icon_key='pill',color='#16A34A')
    op['base_version']=current['_version']
    finance[0].save_category('Computador','expense',ident)
    result=send(sync,op)['results'][0]
    assert result['status']=='conflict' and result['current']['name']=='Computador'


def test_challenge_preview_deposit_link_correction_void_and_replay(sync,finance):
    plan=Plan(start=date.today().replace(day=1).isoformat(),months=3,first=5000,increment=5000)
    preview=ChallengeService(sync[0].db).preview(plan)
    op=command('challenges',name='Reserva',description='',plan=vars(plan),preview_rows=[{k:r[k] for k in ('reference','due','planned','preserved')} for r in preview['rows']])
    target=command('accounts',name='Reserva bancária',kind='Poupança',opening_cents=0,reference_date='2024-01-01')
    dep=command('deposits',installment_id='step:new:'+op['id']+':'+plan.start[:7],amount_cents=5000,
                actual_date=date.today().isoformat(),mode='new_transfer',source_id=finance[1],target_id='new:'+target['id'])
    result=send(sync,op,target,dep)
    assert all(r['status']=='applied' for r in result['results'])
    assert len(result['snapshot']['transfers'])==1
    record=result['snapshot']['deposit_history'][0]
    correction=command('deposits',target=record['id'],amount_cents=4000,actual_date=date.today().isoformat(),reason='Valor correto',notes='')
    correction['base_version']=record['_version']
    result=send(sync,correction)
    assert result['snapshot']['transfers'][0]['amount_cents']==4000
    record=result['snapshot']['deposit_history'][0]
    void=command('deposits','void',record['id'],reason='Cancelado',void_transfer=True);void['base_version']=record['_version']
    result=send(sync,void)
    assert not result['snapshot']['deposits'] and not result['snapshot']['transfers']
    assert result['snapshot']['deposit_history'][0]['voided_at']
    assert len(result['snapshot']['deposit_events'])==3


def test_challenge_rejects_unreviewed_schedule_atomically(sync):
    op=command('challenges',name='Inválido',plan=dict(start='2026-11-01',months=2,first=5000,increment=5000),preview_rows=[])
    result=send(sync,op)
    assert result['results'][0]['status']=='error'
    assert not result['snapshot']['challenges']


def test_existing_entry_can_become_monthly_without_duplicating_first(sync,finance):
    result=send(sync,operation(finance))
    row=result['snapshot']['entries'][0]
    op=dict(id=str(uuid.uuid4()),action='update',target=row['id'],base_version=row['_version'],values=row,repeat='monthly',due_day=int(row['due_date'][-2:]))
    result=send(sync,op)
    assert result['results'][0]['status']=='applied'
    assert len(result['snapshot']['series'])==1
    assert result['results'][0]['entry_id']==row['id']
    assert len([r for r in result['snapshot']['entries'] if r['due_date']==row['due_date']])==1


def test_requested_future_month_generates_canonical_occurrences(sync,finance):
    op=operation(finance);op['repeat']='monthly'
    send(sync,op)
    target=month_add(date.today().replace(day=1).isoformat(),24)
    result=sync[0].synchronize(sync[1],sync[2]['database_id'],[],target)
    assert any(r['due_date'].startswith(target[:7]) for r in result['snapshot']['entries'])
    assert len({(r['series_id'],r['occurrence_month']) for r in result['snapshot']['entries']})==len(result['snapshot']['entries'])


def test_edit_due_following_and_delete_series_preserve_paid(sync,finance):
    start=month_add(date.today().replace(day=1).isoformat(),1)
    create=operation(finance,due_date=start[:7]+'-30');create['repeat']='monthly'
    result=send(sync,create)
    current=result['snapshot']['entries'][0];series=result['snapshot']['series'][0]
    edit=dict(id=str(uuid.uuid4()),action='update',target=current['id'],base_version=current['_version'],
        values={**current,'due_date':start[:7]+'-15'},propagate_due=True,series_version=series['_version'])
    result=send(sync,edit)
    assert result['results'][0]['status']=='applied'
    assert all(e['due_date'].endswith('-15') for e in result['snapshot']['entries'])
    current=result['snapshot']['entries'][0];series=result['snapshot']['series'][0]
    delete=dict(id=str(uuid.uuid4()),action='delete',target=current['id'],base_version=current['_version'],following=True,series_version=series['_version'])
    result=send(sync,delete)
    assert result['results'][0]['status']=='applied' and not result['snapshot']['entries']
