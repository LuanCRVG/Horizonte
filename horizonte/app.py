import argparse
from pathlib import Path
import sqlite3
import sys
from PySide6.QtCore import QLocale, QLockFile
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox
from horizonte.db import Database
from horizonte.paths import data_directory
from horizonte.services.backup import BackupService
from horizonte.services.finance import FinanceService
from horizonte.ui.theme import apply_theme
from horizonte.ui.window import MainWindow


def main():
    parser = argparse.ArgumentParser(description='Horizonte — finanças pessoais offline')
    parser.add_argument('--demo', action='store_true', help='Usar dados fictícios em pasta separada')
    parser.add_argument('--data-dir', type=Path, help='Pasta de dados para desenvolvimento/testes')
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setApplicationName('Horizonte')
    app.setOrganizationName('HorizonteFinancas')
    app.setFont(QFont('Segoe UI', 10))
    QLocale.setDefault(QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil))
    apply_theme(app)
    folder = args.data_dir or (data_directory().with_name('HorizonteFinancasDemo') if args.demo else data_directory())
    if args.demo and folder.resolve() == data_directory().resolve():
        QMessageBox.critical(None, 'Pasta protegida', 'A demonstração precisa de uma pasta diferente da base de dados real.')
        return 1
    db = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(folder / 'horizonte.lock'))
        lock.setStaleLockTime(0)
        if not lock.tryLock(100):
            QMessageBox.information(None, 'Horizonte já aberto', 'Já existe uma instância usando esta pasta de dados. Use a janela aberta.')
            return 0
        db = Database(folder / 'horizonte.sqlite3')
        if args.demo and not db.get_setting('data_reset_at'):
            from horizonte.demo import seed,seed_challenges,seed_recurring,seed_investments
            seed(db)
            seed_challenges(db)
            seed_recurring(db)
            seed_investments(db)
        backup = BackupService(db)
        backup_error = False
        try:
            backup.daily()
        except (OSError, sqlite3.Error, ValueError):
            backup_error = True
        window = MainWindow(FinanceService(db), backup, demo=args.demo, backup_error=backup_error)

        def unexpected_error(exc_type, exc, traceback):
            # Não grava descrições, valores ou dados financeiros em logs.
            QMessageBox.critical(window, 'Operação interrompida', 'Ocorreu um erro inesperado. Feche e reabra o aplicativo. Se o problema continuar, preserve a pasta de dados e use um backup verificado.')

        sys.excepthook = unexpected_error
        window.show()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(2500,window.updates.start_automatic)
        return app.exec()
    except (OSError, sqlite3.Error, ValueError):
        QMessageBox.critical(None, 'Não foi possível abrir o Horizonte', 'Verifique o espaço em disco e o acesso à pasta de dados. Se houve atualização, confirme que o banco é compatível. Nenhum banco existente foi apagado.')
        return 1
    finally:
        if db:
            db.close()

