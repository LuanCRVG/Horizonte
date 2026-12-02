import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QDate,QCoreApplication,QEvent
from horizonte.ui.window import MainWindow
from horizonte.ui.investments import PositionDialog
from horizonte.services.backup import BackupService
from horizonte.services.investments import InvestmentService
from horizonte.investments import units


@pytest.fixture
def app():
    app=QApplication.instance() or QApplication([])
    yield app
    for widget in app.topLevelWidgets():widget.close();widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete);app.processEvents()


def test_aporte_percent_uses_own_fortnight_and_never_changes_cash(app,finance,entry,monkeypatch):
    f,_,_,income,_=finance
    entry(kind='income',category_id=income,value=288700,due='2024-11-15',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    monkeypatch.setattr('horizonte.ui.investments.question',lambda *_:True)
    monkeypatch.setattr('horizonte.ui.investments.QMessageBox.warning',lambda *args:None)
    before=[tuple(r) for r in f.db.conn.execute('SELECT * FROM entries ORDER BY id')]
    try:
        window.navigate(9);assert window.month.isHidden()
        page.targets['acoes'].setValue(25);page.targets['fiis'].setValue(15);page.targets['renda_fixa'].setValue(60)
        assert InvestmentService(f.db).strategy() is None
        page.save_targets();assert page.service.strategy()['acoes']==2500
        page.mode.setCurrentIndex(page.mode.findData('surplus'));page.reference.setDate(QDate(2024,11,1));page.half.setCurrentIndex(0);page.percent.setValue(60)
        page.simulate();assert page.snapshot['aporte']==173220
        assert sum(r['amount'] for r in page.snapshot['assets'])==173220
        page.targets['acoes'].setValue(30);assert page.service.strategy()['acoes']==2500 and page.snapshot is None
        page.load_targets();assert page.targets['acoes'].value()==25
        assert before==[tuple(r) for r in f.db.conn.execute('SELECT * FROM entries ORDER BY id')]
    finally:window.close()


def test_save_percent_no_and_private_portfolio_hide_values(app,finance,monkeypatch):
    f=finance[0];s=InvestmentService(f.db)
    s.save(dict(symbol='ALFA3',name='Teste',asset_class='acoes',quantity_units=units('3'),average_units=units('12'),price_units=units('15')))
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    monkeypatch.setattr('horizonte.ui.investments.question',lambda *_:False)
    try:
        page.targets['acoes'].setValue(100);page.save_targets();assert s.strategy() is None
        window.toggle_privacy()
        assert '••••' in page.metrics[0].value.text() and '••••' in page.positions.item(0,3).text()
    finally:window.close()


def test_missing_prices_or_costs_are_not_presented_as_zero_profit(app,finance):
    f=finance[0];s=InvestmentService(f.db)
    ident=s.save(dict(symbol='ALFA3',name='Teste',asset_class='acoes',quantity_units=units('1'),average_units=units('10')))
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    try:
        assert page.metrics[0].value.text()=='—' and page.metrics[2].value.text()=='—'
        assert 'PARCIAL' in page.metrics[2].heading.text()
        old=s.get(ident);s.save({**old,'average_units':0,'price_units':units('12')},ident=ident,expected_revision=old['revision']);page.refresh()
        assert page.metrics[1].value.text()=='—' and page.metrics[2].value.text()=='—'
    finally:window.close()


def test_position_edit_preserves_source_when_only_quantity_changes(app,finance):
    s=InvestmentService(finance[0].db)
    ident=s.save(dict(symbol='ALFA3',name='Teste',asset_class='acoes',quantity_units=units('1'),average_units=units('10'),price_units=units('12'),checked_at='2026-11-26T12:00:00+00:00',price_source='brapi'))
    dialog=PositionDialog(s,s.get(ident));dialog.quantity.setText('2');dialog.save()
    assert s.get(ident)['price_source']=='brapi' and s.get(ident)['checked_at']=='2026-11-26T12:00:00+00:00'


def test_quote_completion_updates_on_ui_thread_and_invalidates_plan(app,finance):
    f=finance[0];s=InvestmentService(f.db)
    ident=s.save(dict(symbol='ALFA3',name='Teste',asset_class='acoes',quantity_units=units('1'),price_units=units('12')))
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    try:
        page.quote_baseline={ident:s.get(ident)['revision']};page.quote_running=True
        page.quote_queue.put((True,dict(quotes=[dict(symbol='ALFA3',price_units=units('20'))],missing=[])))
        page.poll_quotes()
        assert page.quote_button.isEnabled() and s.get(ident)['price_units']==units('20')
        assert '20,00' in page.positions.item(0,6).text() and page.snapshot is None
    finally:window.close()


def test_import_preserves_existing_position_and_exposes_omitted_reference(app,finance,tmp_path,monkeypatch):
    import json
    from PySide6.QtWidgets import QDialog
    from horizonte.ui.investments import ImportDialog
    f=finance[0];s=InvestmentService(f.db)
    ident=s.save(dict(symbol='ALFA3',name='Existente',asset_class='acoes',quantity_units=units('1')))
    data={'format':'horizonte.investments.v1','source':'Teste','positions':[
        {'symbol':'ALFA3','name':'Registro antigo','asset_class':'acoes','quantity':'9'},
        {'symbol':'BETA11','name':'Fundo teste','asset_class':'fiis','quantity':'2','average_price':'8.5083'},
        {'symbol':'CDB-ANTIGO','name':'Referência antiga','asset_class':'renda_fixa','balance':'100.00','selected':False}]}
    path=tmp_path/'carteira.json';path.write_text(json.dumps(data),encoding='utf-8')
    monkeypatch.setattr('horizonte.ui.investments.QFileDialog.getOpenFileName',lambda *_:(str(path),''))
    monkeypatch.setattr(ImportDialog,'exec',lambda self:QDialog.DialogCode.Accepted)
    monkeypatch.setattr('horizonte.ui.investments.QMessageBox.information',lambda *_:None)
    window=MainWindow(f,BackupService(f.db))
    try:
        page=window.pages[9];page.import_radar()
        assert s.get(ident)['quantity_units']==units('1')
        assert {r['symbol'] for r in s.all()}=={'ALFA3','BETA11'}
        assert 'CDB-ANTIGO' in page.status.text()
    finally:window.close()


def test_csv_export_reconciles_to_aporte(app,finance,tmp_path,monkeypatch):
    import csv
    f=finance[0];InvestmentService(f.db).save_strategy({k:10000 if k=='acoes' else 0 for k in ('acoes','fiis','renda_fixa','exterior','etfs','cripto')})
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    path=tmp_path/'aporte.csv'
    monkeypatch.setattr('horizonte.ui.investments.QFileDialog.getSaveFileName',lambda *_:(str(path),''))
    monkeypatch.setattr('horizonte.ui.investments.QMessageBox.information',lambda *_:None)
    try:
        page.amount.setText('43,62');page.simulate();page.export_plan()
        with path.open(encoding='utf-8-sig') as stream:rows=list(csv.reader(stream,delimiter=';'))
        assert rows[-1]==['TOTAL','','43,62'] and rows[1][2]=='43,62'
    finally:window.close()


def test_trade_form_adds_purchase_and_managed_position_uses_history(app,finance):
    from horizonte.ui.investment_trade_dialogs import InvestmentTradeDialog
    from horizonte.services.investment_trades import InvestmentTradeService
    s=InvestmentService(finance[0].db)
    ident=s.save(dict(symbol='ALFA3',name='Teste',asset_class='acoes',quantity_units=units('2'),average_units=units('10')))
    dialog=InvestmentTradeDialog(s.db,s.get(ident))
    dialog.quantity.setText('2');dialog.price.setText('20');dialog.fees.setText('1');dialog.day.setDate(QDate(2024,1,15))
    assert '41,00' in dialog.total.text() and '15,25' in dialog.preview.text()
    dialog.save();dialog.save()
    assert s.get(ident)['quantity_units']==units('4') and len(InvestmentTradeService(s.db).all())==1
    edit=PositionDialog(s,s.get(ident));assert not edit.quantity.isEnabled() and not edit.average.isEnabled()
    edit.name.setText('Novo nome');edit.save();assert s.get(ident)['name']=='Novo nome'


def test_new_asset_purchase_and_history_privacy(app,finance):
    from horizonte.ui.investment_trade_dialogs import InvestmentTradeDialog
    f=finance[0];dialog=InvestmentTradeDialog(f.db)
    dialog.asset.setEditText('NOVA3');dialog.price.setText('12,50');dialog.quantity.setText('2');dialog.day.setDate(QDate(2024,1,15));dialog.save()
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    try:
        assert page.tabs.count()==4 and page.history.table.rowCount()==1
        assert page.history.metrics[0].value.text()=='R$ 25,00'
        window.toggle_privacy()
        assert '••••' in page.history.metrics[0].value.text() and page.history.table.item(0,3).text()=='••••'
        assert '••••' in page.history.table.item(0,4).text()
    finally:window.close()


def test_agenda_shows_more_than_five_paid_and_pending_titles_with_scroll(app,finance,entry):
    from PySide6.QtCore import Qt
    from horizonte.ui.widgets import date_text
    f=finance[0]
    for i in range(14):entry(description='Conta '+str(i),value=100,due='2024-01-10',status='paid' if i%2 else 'pending',paid='2024-01-10' if i%2 else None)
    entry(description='Outra quinzena',value=100,due='2024-01-30',status='pending',paid=None)
    f.db.set_setting('planning_scope','15')
    window=MainWindow(f,BackupService(f.db));window.show();app.processEvents()
    try:
        window.year.setValue(2024);window.month.setCurrentIndex(0);app.processEvents()
        planning=window.pages[0].planning;planning.select_period('15');app.processEvents()
        assert planning.bills.rowCount()==14
        assert planning.bills.verticalScrollBarPolicy()==Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        assert planning.bills.verticalScrollBar().maximum()>0
        assert {planning.bills.item(i,4).text() for i in range(14)}=={'Pago','Pendente'}
        planning.bills.scrollToBottom();app.processEvents();assert planning.bills.verticalScrollBar().value()>0
        data=planning.service.overview('2024-01-15',scope='15')
        assert len(data['rows'])==7 and len(data['all_rows'])==14 and data['projected']==-1400
    finally:window.close()


def test_fixed_income_application_rescue_and_balance_form(app,finance):
    from horizonte.ui.investment_trade_dialogs import InvestmentTradeDialog
    from horizonte.services.fixed_income import FixedIncomeService
    f=finance[0];s=InvestmentService(f.db)
    ident=s.save(dict(symbol='CDB-TESTE',name='CDB teste',asset_class='renda_fixa',balance_cents=30000,principal_cents=30000))
    dialog=InvestmentTradeDialog(f.db,s.get(ident));dialog.cash_amount.setText('100');dialog.fees.setText('1');dialog.day.setDate(QDate(2024,1,15))
    assert dialog.operation.currentText()=='Aplicação' and not dialog.quantity.isVisibleTo(dialog.form_widget)
    assert '400,00' in dialog.preview.text() and '101,00' in dialog.total.text()
    dialog.save();assert s.get(ident)['balance_cents']==40000
    dialog=InvestmentTradeDialog(f.db,s.get(ident),operation='sell');dialog.cash_amount.setText('100');dialog.cash_principal.setText('100');dialog.day.setDate(QDate(2024,1,20));dialog.save()
    assert s.get(ident)['balance_cents']==30000 and s.get(ident)['principal_cents']==30100
    window=MainWindow(f,BackupService(f.db));page=window.pages[9]
    try:
        page.history.select_position(ident);assert page.history.table.rowCount()==2
        assert {page.history.table.item(i,2).text() for i in range(2)}=={'Aplicação','Resgate'}
        trade=page.history.service.get(page.history.table.item(0,0).data(__import__('PySide6.QtCore',fromlist=['Qt']).Qt.ItemDataRole.UserRole))
        edit=InvestmentTradeDialog(f.db,s.get(ident),trade);edit.save()
        assert len(FixedIncomeService(f.db).all())==2
        window.toggle_privacy();assert '••••' in page.history.metrics[0].value.text()
    finally:window.close()


def test_daily_update_checker_stays_local_until_explicit_start(app,finance,monkeypatch):
    from datetime import date
    f=finance[0];window=MainWindow(f,BackupService(f.db),demo=True)
    try:
        assert window.demo and not window.updates.busy
        monkeypatch.setattr(window.updates,'check',lambda:pytest.fail('Demo não deve consultar a rede.'))
        window.updates.start_automatic()
        window.demo=False
        f.db.set_setting('update_checked',date.today().isoformat()+'|'+window.updates.repo());window.updates.start_automatic()
        c=window.updates;c.request_repo=c.repo();c.busy=True
        c.queue.put((True,dict(available=True,message='Versão fictícia disponível',version='99.0.0',url='https://github.com/exemplo/Horizonte/releases/tag/v99.0.0')))
        c.poll();assert c.banner.isHidden() is False and c.result['version']=='99.0.0'
    finally:window.close()
