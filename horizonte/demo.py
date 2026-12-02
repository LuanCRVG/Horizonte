"""Dados fictícios: executado somente quando --demo está presente."""
from datetime import date
import calendar
from horizonte.services.finance import FinanceService


def seed(db):
    if db.conn.execute('SELECT count(*) FROM accounts').fetchone()[0]:
        return
    service = FinanceService(db)
    today = date.today()
    start = today.replace(day=1)
    checking = service.save_account('Conta do dia a dia', 'Corrente', 100000, start.isoformat())
    reserve = service.save_account('Minha reserva', 'Poupança', 350000, start.isoformat())
    salary = service.save_category('Trabalho', 'income')
    food = service.save_category('Alimentação', 'expense')
    house = service.save_category('Moradia', 'expense')
    health = service.save_category('Saúde', 'expense')
    transport = service.save_category('Transporte', 'expense')
    for i, (title, value, kind, category, due_day) in enumerate([
        ('Recebimento do dia 15', 250000, 'income', salary, 15),
        ('Recebimento do dia 30', 250000, 'income', salary, 30),
        ('Supermercado (total da quinzena)', 42850, 'expense', food, 15),
        ('Aluguel', 160000, 'expense', house, 10),
        ('Saúde (total previsto)', 8540, 'expense', health, 15),
        ('Transporte (quinzena)', 12500, 'expense', transport, 30),
        ('Conta de energia', 17890, 'expense', house, 30),
    ]):
        due = today.replace(day=min(due_day, calendar.monthrange(today.year, today.month)[1])).isoformat()
        service.save_entry(description=title, kind=kind, value=value, account_id=checking, category_id=category, due=due, status='pending', paid=None, request_key=f'demo-entry-{i}')
    service.transfer(checking, reserve, 30000, today.isoformat(), 'Separar para reserva', 'demo-transfer-1')
    db.set_setting('planning_account',checking)


def seed_challenges(db):
    from horizonte.challenge_rules import Plan,month_add
    from horizonte.services.challenges import ChallengeService
    if db.conn.execute("SELECT 1 FROM challenges WHERE request_key='demo-challenge-50'").fetchone():
        return
    service = ChallengeService(db)
    plan = Plan(start=month_add(date.today().replace(day=1).isoformat(),-2),months=12)
    preview = service.preview(plan)
    ident = service.save('Desafio progressivo de R$ 50','Exemplo fictício: 12 depósitos, sem movimentar contas.',plan,'demo-challenge-50',preview_token=preview['token'])
    for index,row in enumerate(service.schedule(ident)[:2]):
        service.add_deposit(row['id'],row['planned_cents'],min(row['due_date'],date.today().isoformat()),f'demo-challenge-deposit-{index}')


def seed_investments(db):
    from horizonte.services.investments import InvestmentService
    from horizonte.investments import units,CLASSES
    service=InvestmentService(db)
    if service.all():return
    for symbol,name,category,sector,quantity,average,price in [('ALFA3','Empresa fictícia Alfa','acoes','Energia','10','25','30'),('BETA11','Fundo fictício Beta','fiis','Papel','10','9','10')]:
        service.save(dict(symbol=symbol,name=name,asset_class=category,sector=sector,quantity_units=units(quantity),average_units=units(average),price_units=units(price),price_source='Exemplo fictício',price_as_of=date.today().isoformat()))
    service.save(dict(symbol='CDB-DEMO',name='Renda fixa fictícia',asset_class='renda_fixa',balance_cents=60000,principal_cents=58000,price_source='Exemplo fictício',price_as_of=date.today().isoformat()))
    service.save_strategy({k:2500 if k=='acoes' else 1500 if k=='fiis' else 6000 if k=='renda_fixa' else 0 for k in CLASSES})
    from horizonte.services.investment_trades import InvestmentTradeService
    from horizonte.services.recurrences import month_add
    trades=InvestmentTradeService(db)
    for symbol,operation,quantity,price,offset in [('ALFA3','buy','2','25',-2),('BETA11','buy','3','10',-1),('ALFA3','sell','1','30',0)]:
        p=next(p for p in service.all() if p['symbol']==symbol)
        trades.save(p['id'],dict(operation=operation,traded_on=month_add(date.today().replace(day=1).isoformat(),offset),quantity_units=units(quantity),price_units=units(price),fees_cents=20),expected_revision=p['revision'],request_key='demo-trade-'+symbol+'-'+operation)


def seed_recurring(db):
    from horizonte.services.recurrences import RecurrenceService
    from horizonte.services.budgets import BudgetService
    service=RecurrenceService(db)
    for key in ('demo-entry-0','demo-entry-1','demo-entry-3','demo-entry-6'):
        entry=db.conn.execute('SELECT * FROM entries WHERE request_key=?',(key,)).fetchone()
        if entry and entry['series_id'] is None:
            fields=dict(description=entry['description'],kind=entry['kind'],value=entry['amount_cents'],account_id=entry['account_id'],category_id=entry['category_id'],due=entry['due_date'],status=entry['status'],paid=entry['paid_date'],notes=entry['notes'],request_key=entry['request_key'],entry_id=entry['id'])
            service.create(fields,int(entry['due_date'][-2:]),'demo-series-'+key)
    budgets=BudgetService(db)
    reference=date.today().replace(day=1).isoformat()
    for category in db.conn.execute("SELECT id,name FROM categories WHERE kind='expense'"):
        if not db.conn.execute('SELECT 1 FROM budgets WHERE month=? AND category_id=?',(reference,category['id'])).fetchone():
            budgets.save(reference,category['id'],200000 if category['name']=='Moradia' else 50000)
