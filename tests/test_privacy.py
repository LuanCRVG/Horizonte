import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QLabel, QTableWidget, QLineEdit
from horizonte.money import brl as raw_brl
from horizonte.ui.privacy import brl, active, set_private
from horizonte.ui.widgets import MoneyEdit
from horizonte.ui.window import MainWindow
from horizonte.services.backup import BackupService


def test_private_toggle_masks_views_and_inputs_but_preserves_data_and_export(finance,entry,tmp_path):
    app=QApplication.instance() or QApplication([])
    f,account,_,income,_=finance
    entry(kind='income',category_id=income,value=288700,due='2024-01-15',status='pending',paid=None)
    window=MainWindow(f,BackupService(f.db),demo=True)
    try:
        window.year.setValue(2024);window.month.setCurrentIndex(0)
        window.pages[0].planning.select_period('15')
        before=f.db.conn.execute('SELECT amount_cents FROM entries').fetchone()[0]
        control=MoneyEdit('2.887,00')
        window.toggle_privacy()
        assert active() and '••••' in window.pages[0].planning.metrics['projected'].value.text()
        assert control.echoMode()==QLineEdit.EchoMode.Password
        assert MoneyEdit('50,00').echoMode()==QLineEdit.EchoMode.Password
        assert f.db.get_setting('private_mode')=='1'
        # Nenhuma tabela retém a quantia anterior em texto visível/acessível.
        for table in window.findChildren(QTableWidget):
            for row in range(table.rowCount()):
                for col in range(table.columnCount()):
                    item=table.item(row,col)
                    assert item is None or '2.887,00' not in item.text()
        assert all('2.887,00' not in label.text() for label in window.findChildren(QLabel))
        assert raw_brl(288700)=='R$ 2.887,00'
        from horizonte.services.reports import ReportService,ReportFilters
        from horizonte.exporting import export_csv
        target=tmp_path/'real.csv';export_csv(ReportService(f.db).build(ReportFilters('2024-01-01','2024-01-31')),target)
        assert '2887,00' in target.read_text(encoding='utf-8-sig')
        window.toggle_privacy()
        assert not active() and control.echoMode()==QLineEdit.EchoMode.Normal
        assert '2.887,00' in window.pages[0].planning.metrics['projected'].value.text()
        assert f.db.conn.execute('SELECT amount_cents FROM entries').fetchone()[0]==before
        window.toggle_privacy();window.close()
        reopened=MainWindow(f,BackupService(f.db),demo=True)
        assert active();reopened.close();reopened.deleteLater()
        control.deleteLater()
    finally:
        set_private(False);window.close();window.deleteLater();app.processEvents()
