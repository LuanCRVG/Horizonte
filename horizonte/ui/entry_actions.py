"""A mesma baixa no resumo e na lista, com a identidade da linha clicada."""
import sqlite3
from PySide6.QtCore import QObject,Qt
from PySide6.QtGui import QAction,QKeySequence
from PySide6.QtWidgets import QMenu
from horizonte.ui.dialogs import EntryDialog,SettlementDialog,error_message
from horizonte.ui.widgets import selected_id


class EntryActions(QObject):
    def __init__(self,window,table):
        super().__init__(table)
        self.window,self.table=window,table
        self.menu=None
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(self.show_menu)
        table.setToolTip('Botão direito: marcar como pago/recebido ou editar. Ctrl+Enter: dar baixa na linha selecionada.')
        shortcut=QAction('Dar baixa',table)
        shortcut.setShortcut(QKeySequence('Ctrl+Return'))
        shortcut.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.triggered.connect(self.settle_current)
        table.addAction(shortcut)

    def menu_for_position(self,position):
        item=self.table.itemAt(position)
        if item is None:
            if position.x()>=0 and position.y()>=0:
                return None  # Espaço vazio não reutiliza a seleção anterior.
            ident=selected_id(self.table)
        else:
            self.table.setCurrentCell(item.row(),item.column())
            self.table.selectRow(item.row())
            ident=item.data(Qt.ItemDataRole.UserRole)
        if ident is None:return None
        row=self.window.service.entry(ident)
        menu=QMenu(self.table)
        income=row['kind']=='income'
        text=('Marcar como recebido' if income else 'Marcar como pago') if row['status']=='pending' else ('Já recebido' if income else 'Já pago')
        action=menu.addAction(text)
        action.setEnabled(row['status']=='pending')
        action.triggered.connect(lambda checked=False:self.settle(ident))
        menu.addSeparator()
        if (not income and row['status']=='paid') or self.window.service.db.conn.execute('SELECT 1 FROM receipts WHERE entry_id=?',(ident,)).fetchone():
            menu.addAction('Comprovantes…',lambda:self.receipts(ident))
        menu.addAction('Editar dados',lambda:self.edit(ident))
        return menu

    def show_menu(self,position):
        try:
            menu=self.menu_for_position(position)
            if menu is not None:
                if self.menu:self.menu.deleteLater()
                self.menu=menu
                anchor=position if position.x()>=0 else self.table.visualItemRect(self.table.currentItem()).center()
                menu.popup(self.table.viewport().mapToGlobal(anchor))
        except (ValueError,sqlite3.Error) as exc:error_message(self.table,exc)

    def settle_current(self):
        ident=selected_id(self.table)
        if ident is not None:self.settle(ident)

    def settle(self,ident):
        try:
            row=self.window.service.entry(ident)
            if row['status']!='pending':return
            if SettlementDialog(self.window.service,row,self.window).exec():self.window.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self.table,exc)

    def edit(self,ident):
        try:
            if EntryDialog(self.window.service,self.window.service.entry(ident),self.window).exec():self.window.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self.table,exc)

    def receipts_current(self):
        ident=selected_id(self.table)
        if ident is not None:self.receipts(ident)

    def receipts(self,ident):
        from horizonte.ui.receipts import ReceiptManager
        try:
            row=self.window.service.entry(ident)
            if row['kind']!='expense' and not self.window.service.db.conn.execute('SELECT 1 FROM receipts WHERE entry_id=?',(ident,)).fetchone():raise ValueError('Escolha uma conta a pagar para consultar os comprovantes.')
            dialog=ReceiptManager(self.window.service,row,self.window);dialog.exec()
            if dialog.changed:self.window.refresh()
        except (ValueError,sqlite3.Error,OSError) as exc:error_message(self.table,exc)
