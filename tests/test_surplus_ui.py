import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QDate,QCoreApplication,QEvent
from horizonte.services.backup import BackupService
from horizonte.services.surplus import SurplusService
from horizonte.services.savings import SavingsService
from horizonte.ui.window import MainWindow


@pytest.fixture
def app():
    application=QApplication.instance() or QApplication([])
    yield application
    for widget in application.topLevelWidgets():widget.close();widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    application.processEvents()


def prepare(finance,entry):
    f,account,other,income,_=finance
    entry(kind='income',category_id=income,value=288700,due='2024-11-15',status='pending',paid=None)
    entry(kind='income',category_id=income,value=10000,due='2024-11-30',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db),demo=True)
    window.year.setValue(2024);window.month.setCurrentIndex(0)
    overview=window.pages[0].planning
    overview.select_period('total');overview.account.setCurrentIndex(overview.account.findData(other));overview.link.setChecked(True)
    page=window.pages[8];page.reference.setDate(QDate(2024,11,1));page.half.setCurrentIndex(0)
    return window,page,overview


def test_can_record_november_15_independently_of_summary_filters(app,finance,entry):
    window,page,overview=prepare(finance,entry)
    before=[tuple(r) for r in finance[0].db.conn.execute('SELECT * FROM entries ORDER BY id')]
    assert not hasattr(overview,'savings')
    assert '15/11/2024' in page.period_note.text()
    assert page.savings.all_button.isEnabled()
    assert '1.732,20' in page.surplus.reserve.value.text()
    page.savings.all_button.click();page.savings.all_button.click()
    records=SavingsService(finance[0].db).all()
    assert len(records)==1 and records[0]['reference_month']=='2024-11-01'
    assert records[0]['half']==1 and records[0]['saved_cents']==173220
    page.half.setCurrentIndex(page.half.findData('30'));page.savings.all_button.click()
    assert len(SavingsService(finance[0].db).all())==2
    assert window.period()==('2024-01-01','2024-01-31')
    assert overview.scope=='total' and overview.link.isChecked()
    assert overview.account.currentData()==finance[2]
    assert [tuple(r) for r in finance[0].db.conn.execute('SELECT * FROM entries ORDER BY id')]==before
    window.navigate(8);assert window.month.isHidden()
    window.navigate(0);assert not window.month.isHidden()


def test_percent_changes_are_preview_until_save_and_yes_confirmation(app,finance,entry,monkeypatch):
    window,page,_=prepare(finance,entry)
    service=SurplusService(finance[0].db);panel=page.surplus
    page.savings.all_button.click()
    original=SavingsService(finance[0].db).all()[0]['planned_cents']
    panel.fun_percent.setValue(25)
    assert panel.reserve_percent.value()==75 and service.percent()==6000
    assert panel.is_dirty() and panel.save_button.isEnabled()
    assert not page.savings.all_button.isEnabled()
    window.refresh();assert panel.reserve_percent.value()==75 and service.percent()==6000
    calls=[]
    def answer_no(*args):calls.append(args);return False
    monkeypatch.setattr('horizonte.ui.surplus.question',answer_no)
    panel.save_button.click()
    assert calls and service.percent()==6000 and panel.is_dirty()
    monkeypatch.setattr('horizonte.ui.surplus.question',lambda *args:True)
    panel.save_button.click()
    assert service.percent()==7500 and not panel.is_dirty()
    assert page.savings.all_button.isEnabled()
    assert SavingsService(finance[0].db).all()[0]['planned_cents']==original
    assert finance[0].db.conn.execute('SELECT count(*) FROM transfers').fetchone()[0]==0


def test_discard_preview_and_own_period_persist_without_changing_summary(app,finance,entry):
    window,page,_=prepare(finance,entry)
    page.surplus.reserve_percent.setValue(80)
    page.surplus.discard_button.click()
    assert page.surplus.reserve_percent.value()==60
    assert SurplusService(finance[0].db).percent()==6000
    page.half.setCurrentIndex(page.half.findData('30'))
    new=MainWindow(finance[0],BackupService(finance[0].db),demo=True)
    assert new.pages[8].reference.date().toString('yyyy-MM')=='2024-11'
    assert new.pages[8].half.currentData()=='30'


def test_area_reads_future_period_without_generating_entries(app,finance):
    from test_recurrences import make
    make(finance,start='2024-01-01',end=None)
    window=MainWindow(finance[0],BackupService(finance[0].db),demo=True)
    before=finance[0].db.conn.execute('SELECT count(*) FROM entries').fetchone()[0]
    selected=window.period()
    window.pages[8].reference.setDate(QDate(2099,11,1))
    assert finance[0].db.conn.execute('SELECT count(*) FROM entries').fetchone()[0]==before
    assert window.period()==selected


def test_keyboard_edit_can_be_saved_with_one_click_and_confirmation(app,finance,entry,monkeypatch):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    window,page,_=prepare(finance,entry)
    window.navigate(8);window.show();app.processEvents()
    panel=page.surplus
    monkeypatch.setattr('horizonte.ui.surplus.question',lambda *args:True)
    panel.reserve_percent.setFocus()
    QTest.keyClick(panel.reserve_percent,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(panel.reserve_percent,'75')
    assert SurplusService(finance[0].db).percent()==6000
    QTest.mouseClick(panel.save_button,Qt.MouseButton.LeftButton)
    assert SurplusService(finance[0].db).percent()==7500
