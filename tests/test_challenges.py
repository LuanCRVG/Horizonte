from contextlib import closing
from datetime import date
import sqlite3
import uuid
import pytest
from horizonte.challenge_rules import Plan,month_add
from horizonte.services.challenges import ChallengeService
from horizonte.services.backup import BackupService,validate_backup


def create(service,plan=None,key=None):
    plan = plan or Plan('2024-01-01',12)
    preview = service.preview(plan)
    return service.save('Reserva','Descrição',plan,key or uuid.uuid4().hex,preview_token=preview['token'])


def test_progressive_example_and_two_completed(db):
    service = ChallengeService(db)
    ident = create(service)
    rows = service.schedule(ident)
    assert [r['planned_cents'] for r in rows] == list(range(5000,60001,5000))
    for row in rows[:2]:
        service.add_deposit(row['id'],row['planned_cents'],row['due_date'],uuid.uuid4().hex)
    totals = service.totals(ident)
    assert (totals['planned'],totals['actual'],totals['remaining'],totals['completed']) == (390000,15000,375000,2)
    assert totals['percent']==385
    assert service.schedule(ident)[1]['accumulated_actual'] == 15000
    assert service.schedule(ident)[2]['accumulated_planned'] == 30000


def test_fixed_and_goal_rounding():
    assert sum(r['planned'] for r in Plan('2024-01-01',12,'fixed',first=10000).schedule()) == 120000
    rows = Plan('2024-01-01',3,'target',target=10000).schedule()
    assert [r['planned'] for r in rows] == [3333,3333,3334]
    assert rows[-1]['accumulated'] == 10000


@pytest.mark.parametrize('year,expected',[(2023,'2023-02-28'),(2024,'2024-02-29'),(2100,'2100-02-28'),(2000,'2000-02-29')])
def test_last_day_and_leap_year(year,expected):
    for due in (0,31):
        assert Plan(f'{year}-02-01',1,'fixed',due_day=due).schedule()[0]['due'] == expected


def test_december_and_year_boundary():
    assert month_add('2024-12-01',1) == '2025-01-01'
    assert month_add('2024-01-01',-1) == '2023-12-01'
    with pytest.raises(ValueError):
        Plan('9999-12-01',2).schedule()


@pytest.mark.parametrize('plan',[Plan('2024-01-02',12),Plan('2024-01-01',0),Plan('2024-01-01',601),Plan('2024-01-01',3,'target',target=2),Plan('2024-01-01',1,first=0),Plan('2024-01-01',2,increment=-1),Plan('2024-01-01',1,due_day=32)])
def test_invalid_plans(plan):
    with pytest.raises(ValueError):
        plan.schedule()


def test_partial_multiple_advance_and_overpayment(db):
    service = ChallengeService(db)
    ident = create(service,Plan('2090-01-01',3,'fixed',first=10000))
    row = service.schedule(ident)[0]
    service.add_deposit(row['id'],4000,'2024-01-02','partial')
    state = service.schedule(ident,today='2091-01-01')[0]
    assert state['state']=='Parcial' and state['overdue']
    service.add_deposit(row['id'],8000,'2024-01-03','remainder')
    rows = service.schedule(ident,today='2091-01-01')
    assert rows[0]['actual_cents']==12000 and rows[0]['excess']==2000
    assert rows[1]['actual_cents']==0
    assert service.totals(ident)['remaining']==18000


def test_duplicate_creation_and_deposit_are_idempotent(db):
    service = ChallengeService(db)
    ident = create(service,key='challenge-once')
    assert create(service,key='challenge-once') == ident
    row = service.schedule(ident)[0]
    first = service.add_deposit(row['id'],1000,'2024-01-02','once')
    assert service.add_deposit(row['id'],1000,'2024-01-02','once') == first
    assert service.totals(ident)['actual']==1000


def test_correction_and_void_preserve_history(db):
    service = ChallengeService(db)
    ident = create(service)
    parcel = service.schedule(ident)[0]
    dep = service.add_deposit(parcel['id'],1000,'2024-01-02','first')
    service.correct_deposit(dep,2500,'2024-01-03','Valor corrigido',expected_revision=1)
    assert service.totals(ident)['actual']==2500
    with pytest.raises(ValueError):
        service.correct_deposit(dep,3000,'2024-01-03','Formulário antigo',expected_revision=1)
    service.void_deposit(dep,'Depósito não ocorreu',expected_revision=2)
    assert service.totals(ident)['actual']==0
    history = service.history(dep)
    assert [r['action'] for r in history]==['created','corrected','voided']
    assert history[1]['old_cents']==1000 and history[1]['new_cents']==2500


def test_progress_only_does_not_touch_accounts(finance):
    finance,a,b,*_ = finance
    service = ChallengeService(finance.db)
    ident = create(service)
    service.add_deposit(service.schedule(ident)[0]['id'],5000,'2024-01-02','progress')
    assert sum(r['balance'] for r in finance.balances()) == 120000


def test_joint_transfer_atomic_and_unique_link(finance):
    finance,a,b,*_ = finance
    service = ChallengeService(finance.db)
    ident = create(service)
    row = service.schedule(ident)[0]
    dep = service.add_deposit(row['id'],5000,'2024-01-02','joint',mode='new_transfer',source=a,target=b)
    assert finance.balances('2024-01-31')[0]['balance']==95000
    transfer_id = service.deposits(row['id'])[0]['transfer_id']
    other = create(service)
    with pytest.raises(ValueError):
        service.add_deposit(service.schedule(other)[0]['id'],5000,'2024-01-02','duplicate-link',mode='existing_transfer',transfer_id=transfer_id)
    service.correct_deposit(dep,6000,'2024-01-03','Ajuste confirmado',expected_revision=1)
    assert finance.balances('2024-01-31')[0]['balance']==94000
    assert finance._get(finance.db.conn,'transfers',transfer_id)['amount_cents']==6000
    finance.void_transfer(transfer_id)
    assert service.totals(ident)['actual']==0
    assert finance.balances('2024-01-31')[0]['balance']==100000


def test_joint_operation_rolls_back_if_deposit_insert_fails(finance):
    finance,a,b,*_ = finance
    service = ChallengeService(finance.db)
    ident = create(service)
    # Restrição artificial simula falha depois de criar a transferência.
    finance.db.conn.executescript("CREATE TRIGGER reject_deposit BEFORE INSERT ON deposits BEGIN SELECT RAISE(ABORT,'test failure'); END;")
    with pytest.raises(sqlite3.IntegrityError):
        service.add_deposit(service.schedule(ident)[0]['id'],5000,'2024-01-02','rollback',mode='new_transfer',source=a,target=b)
    assert not finance.transfers('2024-01-01','2024-01-31')
    assert sum(r['balance'] for r in finance.balances('2024-01-31'))==120000


def test_existing_transfer_not_counted_twice_and_correction_syncs(finance):
    finance,a,b,*_ = finance
    transfer_id = finance.transfer(a,b,4000,'2024-01-02','Reserva','existing')
    service = ChallengeService(finance.db)
    ident = create(service)
    row = service.schedule(ident)[0]
    dep = service.add_deposit(row['id'],4000,'2024-01-02','link',mode='existing_transfer',transfer_id=transfer_id)
    assert finance.balances('2024-01-31')[0]['balance']==96000
    finance.correct_transfer(transfer_id,a,b,7000,'2024-01-04','Reserva corrigida','Valor real',expected_revision=1)
    assert service.totals(ident)['actual']==7000
    assert service.deposits(row['id'])[0]['actual_date']=='2024-01-04'
    service.void_deposit(dep,'Desvincular acompanhamento',expected_revision=2,void_transfer=False)
    assert finance.balances('2024-01-31')[0]['balance']==93000
    assert len(service.available_transfers())==1


def test_void_deposit_and_transfer_together(finance):
    finance,a,b,*_ = finance
    service = ChallengeService(finance.db)
    ident = create(service)
    dep = service.add_deposit(service.schedule(ident)[0]['id'],4000,'2024-01-02','linked',mode='new_transfer',source=a,target=b)
    service.void_deposit(dep,'Estorno conjunto',expected_revision=1,void_transfer=True)
    assert service.totals(ident)['actual']==0
    assert finance.balances('2024-01-31')[0]['balance']==100000


def test_future_edit_preserves_history_and_advanced_deposit(db):
    service = ChallengeService(db)
    start = month_add(date.today().replace(day=1).isoformat(),1)
    ident = create(service,Plan(start,4,'fixed',first=5000))
    rows = service.schedule(ident)
    service.add_deposit(rows[2]['id'],1000,'2024-01-02','advance')
    revision = service.get(ident)['revision']
    plan = Plan(start,5,'fixed',first=9000)
    preview = service.preview(plan,ident)
    assert preview['preserved']==1
    service.save('Reserva','Novo futuro',plan,'edit-future',challenge_id=ident,expected_revision=revision,preview_token=preview['token'])
    after = service.schedule(ident)
    assert after[2]['id']==rows[2]['id'] and after[2]['planned_cents']==5000
    assert after[2]['actual_cents']==1000
    assert after[0]['planned_cents']==9000 and len(after)==5
    assert db.conn.execute('SELECT count(*) FROM schedule_changes').fetchone()[0]>=5


def test_stale_preview_cannot_rewrite_schedule(db):
    service = ChallengeService(db)
    start = month_add(date.today().replace(day=1).isoformat(),1)
    plan = Plan(start,3)
    ident = create(service,plan)
    revision = service.get(ident)['revision']
    preview = service.preview(plan,ident)
    service.add_deposit(service.schedule(ident)[0]['id'],1000,'2024-01-02','after-preview')
    with pytest.raises(ValueError,match='alterações'):
        service.save('Reserva','',plan,'stale',challenge_id=ident,expected_revision=revision,preview_token=preview['token'])


def test_future_realization_and_archived_challenge_rejected(db):
    service = ChallengeService(db)
    ident = create(service)
    parcel = service.schedule(ident)[0]
    with pytest.raises(ValueError):
        service.add_deposit(parcel['id'],100,'9999-01-01','future')
    service.archive(ident)
    with pytest.raises(ValueError):
        service.add_deposit(parcel['id'],100,'2024-01-02','archived')


def test_backup_restores_challenges_and_links(finance):
    finance,a,b,*_ = finance
    service = ChallengeService(finance.db)
    ident = create(service)
    parcel = service.schedule(ident)[0]
    service.add_deposit(parcel['id'],5000,'2024-01-02','saved',mode='new_transfer',source=a,target=b)
    backup = BackupService(finance.db)
    saved = backup.create()
    service.add_deposit(parcel['id'],1000,'2024-01-03','later')
    backup.restore(saved)
    assert service.totals(ident)['actual']==5000
    from horizonte.db import SCHEMA_VERSION
    assert validate_backup(saved)['version']==SCHEMA_VERSION
