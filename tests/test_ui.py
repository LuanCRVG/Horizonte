"""Integração da interface em plataforma offscreen, com banco temporário."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog
from horizonte.services.backup import BackupService
from horizonte.ui.dialogs import AccountDialog, CategoryDialog, EntryDialog, TransferDialog
from horizonte.ui.theme import STYLE,apply_theme
from horizonte.ui.window import MainWindow


@pytest.fixture(scope='module')
def app():
    application = QApplication.instance() or QApplication([])
    for font in ('segoeui.ttf','segoeuib.ttf','seguisym.ttf'):
        path = Path(os.environ.get('WINDIR','C:/Windows')) / 'Fonts' / font
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))
    application.setFont(QFont('Segoe UI',10))
    apply_theme(application)
    yield application
    from PySide6.QtCore import QCoreApplication,QEvent
    for widget in application.topLevelWidgets():
        widget.close();widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    application.processEvents()



@pytest.fixture(autouse=True)
def release_test_windows(app):
    """Recolhe janelas de cada teste para isolar o Qt e a troca de tema."""
    yield
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in app.topLevelWidgets():
        widget.close(); widget.deleteLater()
    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
    app.processEvents()




def test_registry_forms_save_real_data(app, db):
    from horizonte.services.finance import FinanceService
    service = FinanceService(db)
    account = AccountDialog(service)
    account.name.setText('Carteira')
    account.opening.setText('125,50')
    account.submit()
    assert account.result() == QDialog.DialogCode.Accepted
    assert service.accounts()[0]['opening_cents'] == 12550
    category = CategoryDialog(service)
    category.name.setText('Mercado')
    category.submit()
    assert service.categories()[0]['name'] == 'Mercado'


def test_category_picker_search_colors_and_visible_in_forms(app, finance):
    from horizonte.ui.icons import category_icon
    from horizonte.category_styles import CATEGORY_ICONS
    f=finance[0]; row=next(c for c in f.categories() if c['kind']=='expense')
    dialog=CategoryDialog(f,row); picker=dialog.appearance
    picker.search.setText('remédio')
    visible=[picker.icons.item(i) for i in range(picker.icons.count()) if not picker.icons.item(i).isHidden()]
    assert any(i.data(Qt.ItemDataRole.UserRole)=='pill' for i in visible)
    picker.icons.setCurrentItem(next(i for i in visible if i.data(Qt.ItemDataRole.UserRole)=='pill'))
    picker.choose_color('#16a34a'); dialog.save()
    assert picker.value()==('pill','#16A34A')
    assert '#16A34A' in picker.preview_note.text()
    picker.hex.setText('#bad')
    with pytest.raises(ValueError):dialog.save()
    dialog.close()
    window=MainWindow(f,BackupService(f.db))
    try:
        window.refresh(); page=window.pages[3]
        index=next(i for i,r in enumerate(page.rows) if r['id']==row['id'])
        assert page.table.item(index,2).text()=='Pílula'
        assert page.table.item(index,3).text()=='#16A34A'
        assert not page.table.item(index,0).icon().isNull()
        entry=EntryDialog(f); assert not entry.category.itemIcon(entry.category.findData(row['id'])).isNull()
        entry.close()
        for key,_,_ in CATEGORY_ICONS:assert not category_icon(key,'#FFFFFF').isNull()
        assert not hasattr(window,'email') and not hasattr(window.pages[7],'email_settings')
    finally:window.close()


def test_optional_receipt_picker_cancel_then_settle_and_manage(app,finance,entry,tmp_path,monkeypatch):
    from PIL import Image
    from horizonte.ui.dialogs import SettlementDialog
    from horizonte.ui.receipts import ReceiptManager,ReceiptViewer
    from horizonte.services.receipts import ReceiptService
    image=tmp_path/'foto.png';Image.new('RGB',(120,240),'white').save(image)
    f=finance[0];ident=entry(status='pending',paid=None)
    dialog=SettlementDialog(f,f.entry(ident));assert dialog.receipts is not None
    dialog.receipts.add_files([image]);dialog.reject()
    assert f.entry(ident)['status']=='pending' and not ReceiptService(f.db).list(ident)
    paid=SettlementDialog(f,f.entry(ident));paid.when.setDate(QDate(2024,1,15));paid.receipts.add_files([image]);paid.save()
    assert f.entry(ident)['status']=='paid' and len(ReceiptService(f.db).list(ident))==1
    manager=ReceiptManager(f,f.entry(ident));assert len(manager.rows)==1
    viewer=ReceiptViewer(ReceiptService(f.db).get(manager.rows[0]['id']));viewer.show();app.processEvents();viewer.zoom(1.25);viewer.close()
    monkeypatch.setattr('horizonte.ui.receipts.question',lambda *_:False);manager.remove();assert len(manager.rows)==1
    monkeypatch.setattr('horizonte.ui.receipts.question',lambda *_:True);manager.remove();assert not manager.rows and manager.changed
    assert image.exists() and f.entry(ident)['status']=='paid';manager.close()


def test_receipt_failure_rolls_back_payment(app,finance,entry,tmp_path,monkeypatch):
    from PIL import Image
    from horizonte.ui.dialogs import SettlementDialog
    from horizonte.services.receipts import ReceiptService
    image=tmp_path/'foto.png';Image.new('RGB',(100,200),'white').save(image)
    f=finance[0];ident=entry(status='pending',paid=None);before=dict(f.entry(ident))
    dialog=SettlementDialog(f,f.entry(ident));dialog.when.setDate(QDate(2024,1,15));dialog.receipts.add_files([image])
    def fail(*_):raise OSError('Disco indisponível')
    monkeypatch.setattr(ReceiptService,'add',fail)
    with pytest.raises(OSError):dialog.save()
    assert dict(f.entry(ident))==before and not ReceiptService(f.db).list(ident);dialog.close()


def test_receipt_report_ui_filters_and_exports_images(app,finance,entry,tmp_path,monkeypatch):
    from PIL import Image
    from pypdf import PdfReader
    from PySide6.QtWidgets import QFileDialog,QMessageBox
    from horizonte.services.receipts import ReceiptService,prepare_image
    f=finance[0];first=entry(value=12345);entry(value=5000)
    image=tmp_path/'foto.png';Image.new('RGB',(100,200),'white').save(image)
    ReceiptService(f.db).add(first,[prepare_image(image)])
    window=MainWindow(f,BackupService(f.db));panel=window.pages[6].receipts
    try:
        panel.start.setDate(QDate(2024,1,1));panel.end.setDate(QDate(2024,1,31));panel.apply()
        assert len(panel.snapshot.rows)==2 and '173,45' in panel.total.text()
        panel.photos.setCurrentIndex(panel.photos.findData('with'));assert not panel.pdf.isEnabled()
        panel.apply();assert len(panel.snapshot.rows)==1 and '123,45' in panel.total.text()
        target=tmp_path/'comprovantes.pdf'
        monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *_:(str(target),''));monkeypatch.setattr(QMessageBox,'information',lambda *_:None)
        panel.export('pdf');assert sum(len(p.images) for p in PdfReader(target).pages)==1
        panel.photos.setCurrentIndex(panel.photos.findData('without'));panel.apply();assert len(panel.snapshot.rows)==1 and '50,00' in panel.total.text()
    finally:window.close()


@pytest.mark.parametrize('theme',['light','dark'])
def test_completed_challenge_steps_and_reversal(app, finance, theme):
    from horizonte.challenge_rules import Plan
    from horizonte.services.challenges import ChallengeService
    from horizonte.ui.challenges import CHALLENGE_STATE_ROLE
    f=finance[0]; f.db.set_setting('theme',theme); s=ChallengeService(f.db)
    plan=Plan('2024-01-01',2,'fixed',first=5000)
    ident=s.save('Teste verde','',plan,'green-plan',preview_token=s.preview(plan)['token'])
    schedule=s.schedule(ident)
    first=s.add_deposit(schedule[0]['id'],5000,'2024-01-15','green-first')
    s.add_deposit(schedule[1]['id'],1000,'2024-02-15','green-partial')
    window=MainWindow(f,BackupService(f.db)); page=window.pages[5]
    try:
        page.refresh()
        assert page.table.item(0,7).data(CHALLENGE_STATE_ROLE)=='Concluído'
        assert page.table.cellWidget(0,0).objectName()=='challengeDone'
        assert page.table.item(1,7).data(CHALLENGE_STATE_ROLE)=='Parcial'
        window.navigate(5);window.show();app.processEvents()
        from horizonte.ui.theme import colors
        from PySide6.QtGui import QColor
        cell=page.table.visualItemRect(page.table.item(0,1))
        image=page.table.viewport().grab().toImage()
        assert image.pixelColor(cell.left()+2,cell.center().y())==QColor(colors()['success_bg'])
        page.table.selectRow(0);app.processEvents()
        image=page.table.viewport().grab().toImage()
        assert image.pixelColor(cell.left()+2,cell.center().y())==QColor(colors()['success_selected'])
        assert not page.progress.property('completed')
        s.add_deposit(schedule[1]['id'],4000,'2024-02-16','green-rest');page.refresh()
        assert page.progress.property('completed') and page.status.objectName()=='success'
        s.void_deposit(first,'Teste de estorno',expected_revision=1);page.refresh()
        assert page.table.item(0,7).data(CHALLENGE_STATE_ROLE)=='Pendente'
        assert page.table.cellWidget(0,0).objectName()!='challengeDone'
        assert not page.progress.property('completed')
    finally:window.close()


def test_entry_form_saves_pending_then_paid_without_duplicate(app, finance):
    service = finance[0]
    dialog = EntryDialog(service)
    dialog.description.setText('Compras')
    dialog.value.setText('10,01')
    dialog.due.setDate(QDate(2024,1,15))
    dialog.submit()
    rows = service.entries('2024-01-01','2024-01-31')
    assert len(rows) == 1 and rows[0]['status'] == 'pending'
    dialog.submit()  # Reenvio da mesma operação não duplica.
    assert len(service.entries('2024-01-01','2024-01-31')) == 1
    edit = EntryDialog(service, rows[0])
    edit.status.setCurrentIndex(edit.status.findData('paid'))
    edit.paid.setDate(QDate(2024,1,16))
    assert edit.paid.isEnabled()
    edit.submit()
    assert service.summary('2024-01-01','2024-01-31')['expense'] == 1001


def test_transfer_form(app, finance):
    service = finance[0]
    dialog = TransferDialog(service)
    dialog.value.setText('1,01')
    dialog.when.setDate(QDate(2024,1,10))
    dialog.submit()
    assert len(service.transfers('2024-01-01','2024-01-31')) == 1


def test_all_navigation_buttons_and_month_boundaries(app, finance):
    service = finance[0]
    window = MainWindow(service, BackupService(service.db))
    window.show()
    app.processEvents()
    try:
        for index in range(len(window.pages)):
            QTest.mouseClick(window.nav_group.button(index),Qt.MouseButton.LeftButton)
            app.processEvents()
            assert window.stack.currentIndex() == index
        window.year.setValue(2024)
        window.month.setCurrentIndex(0)
        window.move_month(-1)
        assert window.period() == ('2023-12-01','2023-12-31')
        window.move_month(2)
        assert window.period() == ('2024-02-01','2024-02-29')
        page = window.pages[2]
        assert page.end.date() == QDate(2024,2,29)
    finally:
        window.close()


def test_dark_windows_palette_is_replaced_for_popups(app):
    from PySide6.QtGui import QColor,QPalette
    from horizonte.ui.widgets import ReadableComboBox as QComboBox
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Base,QColor('#202020'))
    palette.setColor(QPalette.ColorRole.Text,QColor('#20334f'))
    app.setPalette(palette)
    apply_theme(app)
    combo = QComboBox()
    combo.addItems(['Corrente','Dinheiro','Poupança','Outra'])
    combo.show()
    combo.showPopup()
    app.processEvents()
    try:
        assert combo.view().palette().color(QPalette.ColorRole.Base).name()=='#ffffff'
        assert combo.view().palette().color(QPalette.ColorRole.HighlightedText).name()=='#ffffff'
        from horizonte.ui.theme import LIGHT
        assert combo.view().palette().color(QPalette.ColorRole.Text).name()==LIGHT['text'].lower()
        view = combo.view()
        rect = view.visualRect(combo.model().index(0,0)).adjusted(10,5,-10,-5)
        picture = view.viewport().grab().toImage()
        whites = sum(picture.pixelColor(x,y).red()>240 and picture.pixelColor(x,y).green()>240 and picture.pixelColor(x,y).blue()>240
                     for y in range(rect.top(),rect.bottom()+1) for x in range(rect.left(),rect.right()+1))
        assert whites>5,'A opção selecionada precisa exibir letras brancas sobre o fundo azul.'
    finally:
        combo.hidePopup()
        combo.close()


def test_plan_preview_save_invalidation_and_deposit_form(app,db):
    from horizonte.services.challenges import ChallengeService
    from horizonte.ui.challenge_dialogs import PlanEditor,DepositDialog
    service = ChallengeService(db)
    editor = PlanEditor(service)
    editor.title.setText('Desafio visual')
    editor.preview()
    assert editor.preview_data['total']==390000
    assert editor.save_button.isEnabled()
    editor.first.setText('100,00')
    assert not editor.save_button.isEnabled()
    editor.first.setText('50,00')
    editor.preview()
    editor.submit()
    assert editor.result()==QDialog.DialogCode.Accepted
    ident = service.all()[0]['id']
    parcel = service.schedule(ident)[0]
    deposit = DepositDialog(service,parcel)
    assert deposit.value.text()=='50,00'
    deposit.value.setText('25,00')
    deposit.submit()
    assert deposit.result()==QDialog.DialogCode.Accepted
    assert service.schedule(ident)[0]['state']=='Parcial'


def test_planning_shortcuts_set_pending_income_or_expense(app,finance):
    for kind in ('income','expense'):
        dialog = EntryDialog(finance[0],initial_kind=kind)
        assert dialog.kind.currentData()==kind
        assert dialog.status.currentData()=='pending'
        dialog.reject()


def test_monthly_checkbox_and_future_preview(app,finance):
    from datetime import date
    from horizonte.services.recurrences import RecurrenceService,month_add,month
    from horizonte.ui.recurrences import FutureRuleDialog
    service=finance[0];start=month_add(month(date.today().isoformat()),1)
    dialog=EntryDialog(service,initial_kind='income')
    dialog.description.setText('Salário 30');dialog.value.setText('2.000,00')
    dialog.due.setDate(QDate.fromString(start[:7]+'-30','yyyy-MM-dd') if start[5:7]!='02' else QDate.fromString(start,'yyyy-MM-dd').addDays(27))
    dialog.repetition.setCurrentIndex(dialog.repetition.findData('monthly'));dialog.repeat_day.setCurrentIndex(dialog.repeat_day.findData(30))
    dialog.forever.setChecked(False);dialog.repeat_months.setValue(3)
    dialog.submit()
    assert dialog.result()==QDialog.DialogCode.Accepted
    recurrence=RecurrenceService(service.db)
    assert len(recurrence.all())==1
    editor=FutureRuleDialog(recurrence,recurrence.all()[0]['id'],from_month=start)
    editor.preview();assert editor.preview_data is not None and editor.save_button.isEnabled()
    editor.value.setText('2.100,00');assert not editor.save_button.isEnabled()
    editor.reject()


def test_budget_and_reports_pages_display_applied_data(app,finance,entry):
    service=finance[0];entry(value=125050,status='pending',paid=None)
    window=MainWindow(service,BackupService(service.db))
    window.year.setValue(2024);window.month.setCurrentIndex(0)
    budget=window.pages[4];budget.category.setCurrentIndex(budget.category.findData(finance[4]));budget.value.setText('2.000,00');budget.save()
    assert budget.rows[0]['pending']==125050
    reports=window.pages[6];reports.apply()
    assert len(reports.snapshot.rows)==1 and reports.snapshot.totals['expense_pending']==125050
    assert reports.csv.isEnabled() and reports.pdf.isEnabled()
    reports.search.setText('outro');assert not reports.csv.isEnabled()
    window.close()


def test_context_menu_uses_clicked_row_and_ignores_blank_space(app,finance,entry):
    from PySide6.QtCore import QPoint
    f=finance[0]
    paid=entry(description='Já paga')
    pending=entry(description='Ainda pendente',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    page=window.pages[2];window.navigate(2);window.show();app.processEvents()
    rows={page.table.item(i,0).data(Qt.ItemDataRole.UserRole):i for i in range(page.table.rowCount())}
    page.table.selectRow(rows[paid])
    point=page.table.visualItemRect(page.table.item(rows[pending],0)).center()
    menu=page.entry_actions.menu_for_position(point)
    assert menu.actions()[0].text()=='Marcar como pago' and menu.actions()[0].isEnabled()
    assert page.table.currentRow()==rows[pending] and page.settle_button.isEnabled()
    assert page.entry_actions.menu_for_position(QPoint(10,page.table.viewport().height()-2)) is None
    point=page.table.visualItemRect(page.table.item(rows[paid],0)).center()
    menu=page.entry_actions.menu_for_position(point)
    assert menu.actions()[0].text()=='Já pago' and not menu.actions()[0].isEnabled()
    assert not page.settle_button.isEnabled()
    window.close()


def test_context_receipt_opens_small_dialog_and_refreshes_planning(app,finance,entry,monkeypatch):
    from datetime import date
    from horizonte.ui.dialogs import SettlementDialog
    f,account,_,income,_=finance;today=date.today().isoformat()
    ident=entry(description='Recebimento rápido',kind='income',category_id=income,value=20000,due=today,status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.show();app.processEvents()
    planning=window.pages[0].planning
    before=planning.service.until(today,account_id=account)
    row=next(i for i in range(planning.bills.rowCount()) if planning.bills.item(i,0).data(Qt.ItemDataRole.UserRole)==ident)
    menu=planning.entry_actions.menu_for_position(planning.bills.visualItemRect(planning.bills.item(row,0)).center())
    assert menu.actions()[0].text()=='Marcar como recebido'
    def confirm(dialog):
        assert dialog.value.text()=='200,00'
        assert dialog.when.date()==QDate.currentDate()
        dialog.submit()
        return dialog.result()
    monkeypatch.setattr(SettlementDialog,'exec',confirm)
    menu.actions()[0].trigger()
    after=planning.service.until(today,account_id=account)
    assert f.entry(ident)['status']=='paid' and after['income']==0
    assert after['balance']==before['balance']+20000 and after['projected']==before['projected']
    assert planning.bills.rowCount()==1 and planning.bills.item(0,4).text()=='Recebido'
    window.close()


def test_cancelled_settlement_and_kind_filter(app,finance,entry):
    from horizonte.ui.dialogs import SettlementDialog
    f,_,_,income,_=finance
    ident=entry(status='pending',paid=None)
    entry(kind='income',category_id=income,status='pending',paid=None)
    dialog=SettlementDialog(f,f.entry(ident));dialog.reject()
    assert f.entry(ident)['status']=='pending'
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    page=window.pages[2];page.kind.setCurrentIndex(page.kind.findData('income'))
    assert len(page.rows)==1 and page.rows[0]['kind']=='income'
    assert 'receitas R$ 0,00' in page.totals.text()
    window.close()


def test_theme_changes_live_and_survives_new_database_connection(app,finance):
    from horizonte.db import Database
    from horizonte.services.finance import FinanceService
    from PySide6.QtGui import QPalette
    window=MainWindow(finance[0],BackupService(finance[0].db))
    settings=window.pages[7]
    settings.theme.setCurrentIndex(settings.theme.findData('dark'))
    assert window.theme_mode=='dark' and app.property('horizonte_theme')=='dark'
    assert app.palette().color(QPalette.ColorRole.Window).lightness()<40
    assert 'claro' in window.theme_toggle.accessibleName()
    window.close()
    reopened=Database(finance[0].db.path)
    try:
        fresh=MainWindow(FinanceService(reopened),BackupService(reopened))
        assert fresh.theme_mode=='dark'
        fresh.toggle_theme()
        assert fresh.theme_mode=='light' and fresh.pages[7].theme.currentData()=='light'
        assert reopened.get_setting('theme')=='light'
        fresh.close()
    finally:reopened.close()


@pytest.mark.parametrize('mode',['light','dark'])
def test_theme_popup_text_and_selection_remain_legible(app,mode):
    from PySide6.QtGui import QPalette
    from horizonte.ui.widgets import ReadableComboBox
    apply_theme(app,mode)
    combo=ReadableComboBox();combo.addItems(['Corrente','Poupança','Dinheiro']);combo.show();combo.showPopup();app.processEvents()
    def luminance(color):
        rgb=[color.redF(),color.greenF(),color.blueF()]
        linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
        return sum(v*w for v,w in zip(linear,(.2126,.7152,.0722)))
    def contrast(a,b):
        a,b=sorted((luminance(a),luminance(b)))
        return (b+.05)/(a+.05)
    try:
        palette=combo.view().palette()
        assert contrast(palette.color(QPalette.ColorRole.Text),palette.color(QPalette.ColorRole.Base))>=4.5
        assert contrast(palette.color(QPalette.ColorRole.HighlightedText),palette.color(QPalette.ColorRole.Highlight))>=4.5
        if mode=='dark':assert palette.color(QPalette.ColorRole.Base).lightness()<60
        view=combo.view();picture=view.viewport().grab().toImage()
        rect=view.visualRect(combo.model().index(0,0)).adjusted(10,5,-10,-5)
        white=sum(picture.pixelColor(x,y).lightness()>235 for y in range(rect.top(),rect.bottom()+1) for x in range(rect.left(),rect.right()+1))
        assert white>5,'Seleção deve manter texto branco sobre azul nos dois temas.'
    finally:
        combo.hidePopup();combo.close();apply_theme(app)


def test_overview_separates_budget_from_bank_balance_and_filters_account(app,finance,entry):
    from horizonte.money import brl
    f,account,*_=finance
    entry(value=150000,due='2024-01-15',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    overview=window.pages[0].planning
    overview.select_period('15')
    overview.account.setCurrentIndex(overview.account.findData(account))
    assert overview.metrics['projected'].heading.text()=='FALTA NAS PENDÊNCIAS'
    assert overview.metrics['projected'].value.text()==brl(150000)
    assert overview.metrics['expense'].value.text()==brl(150000)
    assert overview.bills.rowCount()==1
    page=window.pages[0];page.details_toggle.click()
    assert not page.details.isHidden()
    page.details_toggle.click();assert page.details.isHidden()
    window.close()


@pytest.mark.parametrize('theme',['light','dark'])
def test_overview_and_report_show_pending_leftover_and_complete_result_separately(app,finance,entry,theme):
    f,a,_,income,_=finance;f.db.set_setting('theme',theme)
    salary=entry(kind='income',category_id=income,value=250000,due='2024-01-30',status='pending',paid=None)
    entry(value=59333,due='2024-01-30',status='pending',paid=None)
    entry(value=64000,due='2024-01-30',paid='2024-01-20')
    window=MainWindow(f,BackupService(f.db),demo=True)
    try:
        window.year.setValue(2024);window.month.setCurrentIndex(0)
        view=window.pages[0].planning;view.account.setCurrentIndex(view.account.findData(a));view.select_period('30')
        report=window.pages[6].fortnights;report.account.setCurrentIndex(report.account.findData(a));report.period.setCurrentIndex(report.period.findData(2))
        assert view.metrics['projected'].value.text()=='R$ 1.906,67'
        assert report.metrics[2].value.text()=='R$ 1.906,67'
        assert view.metrics['projected'].heading.text()==report.metrics[2].heading.text()=='SOBRA APÓS AS PENDÊNCIAS'
        assert 'R$ 1.266,67' in view.period_result.text() and 'Já pago: R$ 640,00' in view.period_result.text()
        assert 'Resultado completo desta quinzena: R$ 1.266,67' in report.sections[1]['summary'].text()
        row=f.entry(salary);f.settle_entry(salary,250000,'2024-01-30',expected_revision=row['revision']);window.refresh()
        assert view.metrics['projected'].value.text()=='R$ 593,33'
        assert view.metrics['projected'].heading.text()=='FALTA NAS PENDÊNCIAS'
        assert 'R$ 1.266,67' in view.period_result.text()
        window.toggle_privacy()
        assert '1.266,67' not in view.period_result.text() and '640,00' not in view.period_result.text()
        assert '1.266,67' not in report.sections[1]['summary'].text()
    finally:window.close()


def test_overview_large_money_does_not_force_horizontal_scroll(app,finance,entry):
    from horizonte.money import MAX_CENTS
    from PySide6.QtGui import QFontMetrics
    entry(value=MAX_CENTS,due='2024-01-15',status='pending',paid=None)
    window=MainWindow(finance[0],BackupService(finance[0].db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    window.resize(1366,768);window.show();app.processEvents();app.processEvents()
    window.pages[0].planning.select_period('15')
    value=window.pages[0].planning.metrics['expense'].value
    assert QFontMetrics(value.font()).horizontalAdvance(value.text())<=value.contentsRect().width()
    assert window.stack.currentWidget().horizontalScrollBar().maximum()==0
    window.close()


@pytest.mark.parametrize('theme',['light','dark'])
def test_overview_day15_day30_total_and_optional_link_are_consistent(app,finance,entry,theme):
    f,_,_,income,expense=finance;f.db.set_setting('theme',theme)
    for name,kind,value,day in [('Receita 15','income',200000,15),('Conta 15','expense',170000,15),('Receita 30','income',250000,30),('Conta 30','expense',180000,30)]:
        entry(description=name,kind=kind,category_id=income if kind=='income' else expense,value=value,due=f'2024-01-{day:02d}',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0);view=window.pages[0].planning
    try:
        assert not view.link.isChecked()
        for index,scope,result,heading in [(0,'15','R$ 300,00','SOBRA APÓS AS PENDÊNCIAS'),(1,'30','R$ 700,00','SOBRA APÓS AS PENDÊNCIAS'),(2,'total','R$ 1.000,00','SOBRA APÓS AS PENDÊNCIAS')]:
            view.shortcuts[index].click()
            assert view.scope==scope and view.metrics['projected'].value.text()==result
            assert view.metrics['projected'].heading.text()==heading
            assert sum(item.isChecked() for item in view.shortcuts)==1
            assert 'R$ 300,00' in view.cards[0]['projection'].text() and 'R$ 700,00' in view.cards[1]['projection'].text()
        view.shortcuts[1].click();assert view.bills.rowCount()==2
        view.link.setChecked(True)
        assert view.metrics['projected'].value.text()=='R$ 1.000,00' and view.bills.rowCount()==4
        assert view.metrics['projected'].heading.text()=='SOBRA APÓS AS PENDÊNCIAS'
        assert 'R$ 1.000,00' in view.cards[1]['projection'].text() and 'vinculado' in view.cards[1]['projection'].text()
        view.link.setChecked(False);assert view.metrics['projected'].value.text()=='R$ 700,00'
        view.link.setChecked(True);window.close()
        fresh=MainWindow(f,BackupService(f.db));restored=fresh.pages[0].planning
        fresh.year.setValue(2024);fresh.month.setCurrentIndex(0)
        try:
            assert restored.link.isChecked() and restored.scope=='30'
            assert restored.metrics['projected'].value.text()=='R$ 1.000,00'
        finally:fresh.close()
    finally:window.close()


def test_ultrawide_summary_stays_by_navigation_and_reflows_when_window_shrinks(app,finance):
    from PySide6.QtCore import QPoint
    f=finance[0];window=MainWindow(f,BackupService(f.db))
    window.resize(3440,1440);window.show();app.processEvents();app.processEvents()
    page=window.pages[0]
    before=[tuple(r) for r in f.db.conn.execute('SELECT * FROM entries ORDER BY id')]
    try:
        assert window.title.mapTo(window,QPoint()).x()<=window.sidebar.width()+32
        page.details_toggle.click();app.processEvents();app.processEvents()
        assert page.analysis_column.x()>page.planning.x()+page.planning.width()
        assert page.history.y()>=page.planning.y()+page.planning.height()
        for width,height in ((1920,1080),(1366,768)):
            window.resize(width,height);app.processEvents();app.processEvents()
            assert page.details_toggle.isChecked() and page.details.isVisible()
            assert page.analysis_column.y()>=page.planning.y()+page.planning.height()
            assert page.history.parentWidget() is page.details
            assert window.stack.currentWidget().horizontalScrollBar().maximum()==0
        window.resize(3440,1440);app.processEvents();app.processEvents()
        page.details_toggle.click();app.processEvents();app.processEvents()
        assert not page.history.isVisible()
        assert page.planning.width()>=window.width()-window.sidebar.width()-80
        assert [tuple(r) for r in f.db.conn.execute('SELECT * FROM entries ORDER BY id')]==before
    finally:window.close()


def test_overview_period_cards_help_and_privacy_preserve_financial_entries(app,finance,entry):
    f,_,_,income,expense=finance
    for kind,value,day in [('income',200000,15),('expense',170000,15),('income',250000,30),('expense',180000,30)]:
        entry(kind=kind,category_id=income if kind=='income' else expense,value=value,due=f'2024-01-{day}',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    view=window.pages[0].planning
    before=[tuple(r) for r in f.db.conn.execute('SELECT * FROM entries ORDER BY id')]
    try:
        view.period_buttons[0].click()
        assert view.scope=='15' and view.metrics['projected'].value.text()=='R$ 300,00'
        view.period_buttons[1].click()
        assert view.scope=='30' and view.metrics['projected'].value.text()=='R$ 700,00'
        view.help_button.click();assert not view.explanation.isHidden()
        view.help_button.click();assert view.explanation.isHidden()
        window.toggle_privacy()
        assert all(bar.value()==0 for bar in view.commitment_bars)
        assert all(note.text()=='Valores ocultos' for note in view.commitment_notes)
        window.toggle_privacy()
        assert all(bar.value()>0 for bar in view.commitment_bars)
        assert [tuple(r) for r in f.db.conn.execute('SELECT * FROM entries ORDER BY id')]==before
    finally:window.close()


def test_overview_custom_date_updates_month_without_linking(app,finance,entry):
    f=finance[0];entry(value=10000,due='2024-02-20',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));view=window.pages[0].planning
    try:
        view.cutoff.setDate(QDate(2024,2,20))
        assert window.period()==('2024-02-01','2024-02-29')
        assert view.scope=='date' and not view.link.isChecked()
        assert view.metrics['projected'].value.text()=='R$ 100,00' and view.metrics['projected'].heading.text()=='FALTA NAS PENDÊNCIAS'
        assert view.cards[1]['range'].text()=='16 — 29'
        view.shortcuts[1].click();assert view.cutoff.date()==QDate(2024,2,29)
    finally:window.close()


def test_fortnight_report_ui_selection_totals_and_invalidation(app,finance,entry):
    f=finance[0];entry(value=10000,due='2024-01-15',status='pending',paid=None)
    entry(value=20000,due='2024-01-30',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    reports=window.pages[6];panel=reports.fortnights
    panel.period.setCurrentIndex(panel.period.findData(0))
    assert reports.tabs.currentIndex()==0 and len(panel.snapshot.sections)==2
    assert panel.snapshot.totals['payable_until_end']==30000
    assert panel.csv.isEnabled() and panel.pdf.isEnabled()
    panel.period.setCurrentIndex(panel.period.findData(2))
    assert panel.csv.isEnabled() and panel.pdf.isEnabled()
    assert len(panel.snapshot.sections)==1 and panel.snapshot.sections[0].number==2
    assert panel.sections[0]['box'].isHidden() and not panel.sections[1]['box'].isHidden()
    assert panel.snapshot.totals['expense_pending']==20000 and panel.snapshot.totals['carried_expense']==10000
    assert panel.metrics[1].value.text()=='R$ 200,00'
    assert panel.metrics[2].value.text()=='R$ 200,00' and panel.metrics[2].heading.text()=='FALTA NAS PENDÊNCIAS'
    assert panel.sections[1]['carry'].isHidden()
    panel.invalidate();assert panel.metrics[2].value.text()=='—' and panel.sections[1]['box'].isHidden()
    window.close()


@pytest.mark.parametrize('theme',['light','dark'])
def test_fortnight_surplus_switches_automatically_between_separate_and_total(app,finance,entry,theme):
    f,_,_,income,_=finance;f.db.set_setting('theme',theme)
    for name,kind,value,day in [('Receita 15','income',200000,15),('Conta 15','expense',170000,15),('Receita 30','income',250000,30),('Conta 30','expense',180000,30)]:
        entry(description=name,kind=kind,category_id=income if kind=='income' else finance[4],value=value,due=f'2024-01-{day:02d}',status='pending',paid=None)
    entry(description='Conta de outro mês',value=10000,due='2023-12-20',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2024);window.month.setCurrentIndex(0)
    panel=window.pages[6].fortnights
    try:
        for selected,expected,heading,payable in [(1,'R$ 300,00','SOBRA APÓS AS PENDÊNCIAS','R$ 1.700,00'),(2,'R$ 700,00','SOBRA APÓS AS PENDÊNCIAS','R$ 1.800,00'),(0,'R$ 2.100,00','SALDO ACUMULADO PREVISTO','R$ 3.600,00')]:
            panel.period.setCurrentIndex(panel.period.findData(selected))
            assert panel.metrics[2].value.text()==expected and panel.metrics[2].heading.text()==heading
            assert panel.metrics[1].value.text()==payable
            assert panel.snapshot.selected==selected and panel.pdf.isEnabled()
            assert panel.sections[0]['box'].isHidden()==(selected==2)
            assert panel.sections[1]['box'].isHidden()==(selected==1)
    finally:window.close()


@pytest.mark.parametrize('decision', ['cancel', 'close', 'confirm'])
def test_settings_reset_confirmation_and_all_views(app, db, monkeypatch, decision):
    from horizonte.demo import seed, seed_challenges, seed_recurring
    from horizonte.services.finance import FinanceService
    from horizonte.services.reset import DATA_TABLES
    from PySide6.QtWidgets import QMessageBox
    seed(db);seed_challenges(db);seed_recurring(db)
    db.set_setting('theme','dark')
    window=MainWindow(FinanceService(db),BackupService(db),demo=True)
    before={table:db.conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in DATA_TABLES}
    settings=window.pages[7];messages=[]
    def decide(box):
        assert 'Tem certeza' in box.text() and 'desafios' in box.informativeText()
        assert box.defaultButton().text()=='Cancelar' and box.escapeButton().text()=='Cancelar'
        if decision=='close':box.reject()
        elif decision=='cancel':box.defaultButton().click()
        else:
            next(b for b in box.buttons() if box.buttonRole(b)==QMessageBox.ButtonRole.DestructiveRole).click()
        return box.result()
    monkeypatch.setattr(QMessageBox,'exec',decide)
    monkeypatch.setattr(QMessageBox,'information',lambda parent,title,text:messages.append((title,text)))
    # Mesmo com filtros de data inválidos, a limpeza não deixa a tela com dados antigos.
    window.pages[2].start.setDate(QDate(2090,1,1))
    window.pages[6].start.setDate(QDate(2090,1,1))
    try:
        settings.reset_button.click()
        if decision!='confirm':
            assert {table:db.conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in DATA_TABLES}==before
            assert not messages and not list(window.backup.local_folder.glob('horizonte-pre-limpeza-*.sqlite3'))
            return
        assert all(db.conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0]==0 for table in DATA_TABLES)
        assert db.get_setting('theme')=='dark' and window.theme_mode=='dark'
        assert window.pages[0].planning.bills.rowCount()==0
        assert window.pages[0].planning.metrics['projected'].value.text()=='R$ 0,00'
        assert not window.pages[2].rows and not window.pages[2].recurring.rows
        assert window.pages[1].table.rowCount()==0 and window.pages[3].table.rowCount()==0
        assert not window.pages[4].rows and not window.pages[5].rows
        assert not window.pages[6].snapshot.rows and not window.pages[6].fortnights.snapshot.rows
        assert window.pages[6].fortnights.snapshot.totals['projected']==0
        assert settings.reset_button.isEnabled()
        assert messages[0][0]=='Dados zerados' and db.get_setting('last_backup_path') in messages[0][1]
        for index in range(len(window.pages)):window.navigate(index)
        window.backup.restore(Path(db.get_setting('last_backup_path')));window.refresh()
        assert window.pages[2].rows and window.pages[5].rows
    finally:
        window.close()


def test_settings_reset_backup_failure_shows_error_and_keeps_data(app,finance,entry,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    import horizonte.ui.pages as pages
    ident=entry();window=MainWindow(finance[0],BackupService(finance[0].db));errors=[]
    def confirm(box):
        next(b for b in box.buttons() if box.buttonRole(b)==QMessageBox.ButtonRole.DestructiveRole).click()
        return box.result()
    def unavailable(**kwargs):raise OSError('Backup indisponível')
    monkeypatch.setattr(QMessageBox,'exec',confirm)
    monkeypatch.setattr(window.backup,'create',unavailable)
    monkeypatch.setattr(pages,'error_message',lambda parent,error:errors.append(str(error)))
    try:
        window.pages[7].reset_button.click()
        assert errors==['Backup indisponível'] and finance[0].entry(ident)
        assert window.pages[7].reset_button.isEnabled()
    finally:window.close()


@pytest.mark.parametrize('raw,expected',[('1500','1.500,00'),('1.234,5','1.234,50'),('0','0,00'),('',''),('12,345','12,345')])
def test_money_formats_on_tab_without_rounding_invalid_text(app,finance,raw,expected):
    dialog=EntryDialog(finance[0]);dialog.show();app.processEvents()
    try:
        dialog.value.setFocus();dialog.value.setText(raw);app.processEvents()
        QTest.keyClick(dialog.value,Qt.Key.Key_Tab);app.processEvents()
        assert dialog.value.text()==expected and not dialog.value.hasFocus()
    finally:dialog.reject()


def test_opening_negative_money_formats_on_tab(app,db):
    from horizonte.services.finance import FinanceService
    dialog=AccountDialog(FinanceService(db));dialog.show();app.processEvents()
    try:
        dialog.opening.setFocus();dialog.opening.setText('-1250,5');app.processEvents()
        QTest.keyClick(dialog.opening,Qt.Key.Key_Tab);app.processEvents()
        assert dialog.opening.text()=='-1.250,50'
    finally:dialog.reject()


@pytest.mark.parametrize('basis,amounts',[('total',[3333,3333,3334]),('each',[10000,10000,10000])])
def test_installments_form_preview_and_saved_values(app,finance,basis,amounts):
    dialog=EntryDialog(finance[0]);dialog.show();app.processEvents()
    try:
        assert [dialog.repetition.itemText(i) for i in range(dialog.repetition.count())]==['Não recorrente','Parcelar','Fixa mensal']
        dialog.repetition.setCurrentIndex(dialog.repetition.findData('installments'))
        dialog.installment_basis.setCurrentIndex(dialog.installment_basis.findData(basis))
        dialog.installment_count.setValue(3);dialog.description.setText('Compra em parcelas')
        dialog.value.setText('100');dialog.due.setDate(QDate(2092,1,31));app.processEvents()
        assert not dialog.installment_note.isHidden() and 'Última: 31/03/2092' in dialog.installment_note.text()
        dialog.submit();assert dialog.result()==QDialog.DialogCode.Accepted
        rows=finance[0].db.conn.execute('SELECT * FROM entries ORDER BY occurrence_month').fetchall()
        assert [r['amount_cents'] for r in rows]==amounts
        assert [r['installment_number'] for r in rows]==[1,2,3]
    finally:dialog.close()


@pytest.mark.parametrize('answer',[True,False,None])
def test_question_buttons_are_portuguese_and_cancel_is_safe(app,monkeypatch,answer):
    from PySide6.QtWidgets import QMessageBox
    from horizonte.ui.confirmations import question
    def choose(box):
        assert {b.text() for b in box.buttons()}=={'Sim','Não','Cancelar'}
        assert box.defaultButton().text()=='Cancelar' and box.escapeButton().text()=='Cancelar'
        if answer is None:box.reject()
        else:box.button(QMessageBox.StandardButton.Yes if answer else QMessageBox.StandardButton.No).click()
        return box.result()
    monkeypatch.setattr(QMessageBox,'exec',choose)
    assert question(None,'Teste','Confirmar?',allow_cancel=True) is answer


@pytest.mark.parametrize('scope',['single','yes','no'])
def test_edit_due_scope_choices(app,finance,monkeypatch,scope):
    from PySide6.QtWidgets import QMessageBox
    from horizonte.services.recurrences import RecurrenceService
    f,a,_,_,expense=finance;s=RecurrenceService(f.db)
    fields=dict(description='Mensal',kind='expense',value=10000,account_id=a,category_id=expense,due='2092-01-31',status='pending',paid=None,request_key='ui-due')
    series=s.create(fields,31,'ui-due',end_month='2092-03-01');s.generate_through('2092-03-01')
    before=f.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month',(series,)).fetchall()
    def choose(box):
        assert {b.text() for b in box.buttons()}=={'Sim','Não'}
        assert box.defaultButton().text()=='Não'
        box.button(QMessageBox.StandardButton.Yes if scope=='yes' else QMessageBox.StandardButton.No).click()
        return box.result()
    monkeypatch.setattr(QMessageBox,'exec',choose)
    dialog=EntryDialog(f,before[0])
    try:
        assert not dialog.propagate_due.isEnabled()
        dialog.due.setDate(QDate(2092,1,15));assert dialog.propagate_due.isEnabled()
        dialog.propagate_due.setChecked(scope!='single');dialog.submit()
        after=f.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month',(series,)).fetchall()
        if scope=='no':
            assert [dict(r) for r in after]==[dict(r) for r in before]
            assert dialog.result()==QDialog.DialogCode.Rejected and dialog.save_button.isEnabled()
        else:
            assert dialog.result()==QDialog.DialogCode.Accepted and after[0]['due_date']=='2092-01-15'
            assert [r['due_date'][-2:] for r in after[1:]]==(['15','15'] if scope=='yes' else ['29','31'])
    finally:dialog.close()


@pytest.mark.parametrize('answer',[True,False,None])
def test_delete_recurring_scope_choices(app,finance,monkeypatch,answer):
    from PySide6.QtWidgets import QMessageBox
    from horizonte.services.recurrences import RecurrenceService
    f,a,_,_,expense=finance;s=RecurrenceService(f.db)
    fields=dict(description='Mensal',kind='expense',value=10000,account_id=a,category_id=expense,due='2092-01-15',status='pending',paid=None,request_key='ui-delete')
    series=s.create(fields,15,'ui-delete',end_month='2092-03-01');s.generate_through('2092-03-01')
    window=MainWindow(f,BackupService(f.db));window.year.setValue(2092);window.month.setCurrentIndex(0)
    page=window.pages[2];page.table.selectRow(0)
    def choose(box):
        assert 'Deseja excluir também a recorrência' in box.text()
        assert {b.text() for b in box.buttons()}=={'Sim','Não','Cancelar'}
        if answer is None:box.reject()
        else:box.button(QMessageBox.StandardButton.Yes if answer else QMessageBox.StandardButton.No).click()
        return box.result()
    monkeypatch.setattr(QMessageBox,'exec',choose)
    try:
        page.remove()
        rows=f.db.conn.execute('SELECT * FROM entries WHERE series_id=? ORDER BY occurrence_month',(series,)).fetchall()
        assert [bool(r['deleted_at']) for r in rows]==([True,True,True] if answer is True else [True,False,False] if answer is False else [False,False,False])
    finally:window.close()

