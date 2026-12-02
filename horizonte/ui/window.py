import calendar
import sqlite3
from datetime import date
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QHBoxLayout, QMainWindow, QMessageBox,
    QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,QMenu,QApplication,QFrame,
)
from horizonte.ui.dialogs import EntryDialog
from horizonte import __version__
from horizonte.ui.widgets import ReadableComboBox as QComboBox
from horizonte.ui.challenges import ChallengesPage
from horizonte.ui.financial_pages import BudgetsPage,ReportsPage
from horizonte.ui.savings_page import SavingsPlanningPage
from horizonte.ui.investments import InvestmentsPage
from horizonte.services.recurrences import RecurrenceService
from horizonte.ui.dialogs import error_message
from horizonte.ui.icons import icon
from horizonte.ui.pages import RegistryPage, SettingsPage, SummaryPage, TransactionsPage
from horizonte.ui.widgets import button, label
from horizonte.ui.theme import apply_theme,PALETTES,colors
from horizonte.ui.privacy import active as private_active, set_private

MONTHS = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro']


class MainWindow(QMainWindow):
    def __init__(self, service, backup, *, demo=False, backup_error=False):
        super().__init__()
        self.service, self.backup = service, backup
        self.demo=bool(demo)
        set_private(service.db.get_setting('private_mode','0')=='1')
        self.theme_mode=service.db.get_setting('theme','light')
        if self.theme_mode not in PALETTES:self.theme_mode='light'
        if QApplication.instance().property('horizonte_theme')!=self.theme_mode:
            apply_theme(QApplication.instance(),self.theme_mode)
        self.recurrences=RecurrenceService(service.db)
        self.setWindowTitle('Horizonte · Finanças pessoais' + (' · DEMONSTRAÇÃO' if demo else ''))
        self.setWindowIcon(icon())
        available=self.screen().availableGeometry()
        self.setMinimumSize(900, 420)
        self.resize(max(900,min(1366,available.width()-16)),max(420,min(768,available.height()-40)))
        root = QWidget()
        self.setCentralWidget(root)
        overall = QHBoxLayout(root)
        overall.setContentsMargins(0, 0, 0, 0)
        overall.setSpacing(0)
        sidebar = QWidget()
        sidebar.setObjectName('sidebar')
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 25, 16, 18)
        side.setSpacing(4)
        brand = QHBoxLayout()
        logo = label('')
        logo.setPixmap(icon().pixmap(35, 35));logo.setFixedWidth(39)
        brand.addWidget(logo)
        brand.addWidget(label('Horizonte', 'brand'),1)
        side.addLayout(brand)
        side.addWidget(label('  Seu dinheiro, com clareza.', 'brandSub'))
        side.addSpacing(10)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.names = ['Resumo', 'Minhas contas', 'Pagar e receber', 'Categorias', 'Orçamentos', 'Desafios', 'Relatórios', 'Configurações', 'Guardar e aproveitar','Investimentos']
        for section,indices in [('DIA A DIA',(0,2,1)),('SEU FUTURO',(8,9,4,5,6)),('ORGANIZAÇÃO',(3,7))]:
            side.addWidget(label(section,'navSection'))
            for index in indices:
                nav = button(self.names[index], lambda checked=False, i=index: self.navigate(i))
                nav.setObjectName('nav')
                nav.setIconSize(QSize(20, 20));nav.setCheckable(True)
                self.nav_group.addButton(nav, index)
                side.addWidget(nav)
        side.addStretch()
        side.addWidget(label('●  Demonstração' if demo else '●  Dados neste computador', 'localBadge'))
        side.addWidget(label('  Horizonte para Windows · '+__version__, 'sideNote'))
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setWidget(sidebar)
        side_scroll.setFixedWidth(228)
        self.sidebar = side_scroll
        overall.addWidget(side_scroll)
        main = QVBoxLayout()
        main.setContentsMargins(0,0,0,0);main.setSpacing(0)
        topbar=QFrame();topbar.setObjectName('topbar')
        header = QHBoxLayout(topbar);header.setContentsMargins(26,11,26,11);header.setSpacing(10)
        self.tagline = label('MEU ESPAÇO FINANCEIRO', 'workspace')
        header.addWidget(self.tagline)
        header.addStretch()
        self.month_selector=QFrame();self.month_selector.setObjectName('monthSelector')
        selector=QHBoxLayout(self.month_selector);selector.setContentsMargins(4,2,4,2);selector.setSpacing(3)
        self.previous_month=button('‹', lambda: self.move_month(-1));self.previous_month.setObjectName('monthArrow')
        self.previous_month.setFixedWidth(29);self.previous_month.setToolTip('Mês anterior');selector.addWidget(self.previous_month)
        self.month = QComboBox()
        self.month.addItems(MONTHS)
        self.month.setCurrentIndex(date.today().month - 1)
        self.month.setFixedWidth(109);self.month.setAccessibleName('Mês de referência')
        self.year = QSpinBox()
        self.year.setRange(1900, 9999)
        self.year.setValue(date.today().year)
        self.year.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.year.setFixedWidth(56);self.year.setAccessibleName('Ano de referência')
        selector.addWidget(self.month);selector.addWidget(self.year)
        self.next_month=button('›', lambda: self.move_month(1));self.next_month.setObjectName('monthArrow')
        self.next_month.setFixedWidth(29);self.next_month.setToolTip('Próximo mês');selector.addWidget(self.next_month)
        header.addWidget(self.month_selector)
        self.period_controls=(self.month_selector,self.previous_month,self.month,self.year,self.next_month)
        self.sync_button=button('Sincronizar',self.open_local_sync);self.sync_button.setIcon(icon('sync'))
        self.sync_button.setToolTip('Sincronizar com seu celular');self.sync_button.setAccessibleName('Sincronizar com seu celular')
        header.addWidget(self.sync_button)
        self.theme_toggle=button('',self.toggle_theme)
        self.theme_toggle.setObjectName('themeToggle')
        self.theme_toggle.setFixedWidth(38)
        self.update_theme_control()
        header.addWidget(self.theme_toggle)
        self.private_toggle=button('',self.toggle_privacy)
        self.private_toggle.setObjectName('privateToggle');self.private_toggle.setFixedWidth(38)
        self.update_privacy_control();header.addWidget(self.private_toggle)
        add=button('+ Adicionar',lambda:None,True);add.setMinimumWidth(117)
        menu=QMenu(add)
        menu.addAction('Conta a pagar',lambda:self.new_entry(initial_kind='expense'))
        menu.addAction('Conta a receber',lambda:self.new_entry(initial_kind='income'))
        add.setMenu(menu)
        header.addWidget(add)
        main.addWidget(topbar)
        workspace=QWidget()
        content=QVBoxLayout(workspace);content.setContentsMargins(28,23,28,20);content.setSpacing(18)
        content_row=QHBoxLayout();content_row.setContentsMargins(0,0,0,0);content_row.setSpacing(0)
        content_row.addWidget(workspace,1)
        main.addLayout(content_row,1)
        self.notice = label('⚠ O backup diário falhou. Confira o destino em Configurações e faça uma cópia manual.', 'warning')
        self.notice.setWordWrap(True)
        self.notice.setVisible(backup_error)
        content.addWidget(self.notice)
        from horizonte.ui.updates import UpdateController
        self.updates=UpdateController(self);content.addWidget(self.updates.banner)
        headings = QVBoxLayout()
        headings.setSpacing(5)
        self.title = label('Visão geral', 'title')
        self.title.setWordWrap(True)
        self.subtitle = label('', 'subtitle')
        self.subtitle.setWordWrap(True)
        headings.addWidget(self.title)
        headings.addWidget(self.subtitle)
        content.addLayout(headings)
        self.stack = QStackedWidget()
        self.pages = [
            SummaryPage(self), RegistryPage(self, 'accounts'), TransactionsPage(self), RegistryPage(self, 'categories'),
            BudgetsPage(self),
            ChallengesPage(self),
            ReportsPage(self),
            SettingsPage(self),
            SavingsPlanningPage(self),
            InvestmentsPage(self),
        ]
        for page in self.pages:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)
        content.addWidget(self.stack, 1)
        overall.addLayout(main, 1)
        self.month.currentIndexChanged.connect(self.month_changed)
        self.year.valueChanged.connect(self.month_changed)
        self.refresh()
        self.navigate(0)

    def open_local_sync(self):
        from horizonte.ui.local_sync import LocalSyncDialog
        LocalSyncDialog(self).exec()

    def update_theme_control(self):
        target='claro' if self.theme_mode=='dark' else 'escuro'
        self.theme_toggle.setIcon(icon('sun' if self.theme_mode=='dark' else 'moon'))
        self.theme_toggle.setToolTip('Ativar tema '+target)
        self.theme_toggle.setAccessibleName('Ativar tema '+target)

    def set_theme(self,mode):
        if mode not in PALETTES:raise ValueError('Escolha o tema claro ou escuro.')
        self.service.db.set_setting('theme',mode)
        self.theme_mode=mode
        apply_theme(QApplication.instance(),mode)
        self.update_theme_control()
        self.update_navigation_icons()
        self.sync_button.setIcon(icon('sync'))
        if hasattr(self,'pages'):self.pages[7].sync_theme()
        self.update_privacy_control()

    def update_navigation_icons(self):
        for index,text in enumerate(self.names):
            nav=self.nav_group.button(index)
            nav.setIcon(icon('Contas' if index==1 else 'Transações' if index==2 else text,
                             color=colors()['accent' if nav.isChecked() else 'muted']))

    def toggle_theme(self):
        try:self.set_theme('light' if self.theme_mode=='dark' else 'dark')
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def period(self):
        
        year, month = self.year.value(), self.month.currentIndex() + 1
        return date(year, month, 1).isoformat(), date(year, month, calendar.monthrange(year, month)[1]).isoformat()

    def update_privacy_control(self):
        private=private_active()
        self.private_toggle.setIcon(icon('eye_off' if private else 'eye'))
        text='Mostrar valores · desativar modo privado' if private else 'Ocultar valores · ativar modo privado'
        self.private_toggle.setToolTip(text);self.private_toggle.setAccessibleName(text)

    def toggle_privacy(self):
        try:
            enabled=not private_active()
            self.service.db.set_setting('private_mode','1' if enabled else '0')
            set_private(enabled);self.update_privacy_control();self.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'sidebar'):
            self.sidebar.setFixedWidth(218 if self.width()<1120 else 228)
        if hasattr(self,'tagline'):
            self.tagline.setVisible(self.width()>=1320)
        if hasattr(self,'sync_button'):
            self.sync_button.setText('Sincronizar' if self.width()>=1200 else '')

    def move_month(self, delta):
        index = self.year.value() * 12 + self.month.currentIndex() + delta
        year, month = divmod(index, 12)
        if not 1900 <= year <= 9999:
            return
        self.year.blockSignals(True)
        self.month.blockSignals(True)
        self.year.setValue(year)
        self.month.setCurrentIndex(month)
        self.year.blockSignals(False)
        self.month.blockSignals(False)
        self.month_changed()

    def month_changed(self):
        self.pages[2].month_changed()
        self.pages[6].month_changed()
        try:self.refresh()
        except (ValueError,sqlite3.Error) as exc:
            previous=getattr(self,'_last_period',(date.today().year,date.today().month))
            self.year.blockSignals(True);self.month.blockSignals(True)
            self.year.setValue(previous[0]);self.month.setCurrentIndex(previous[1]-1)
            self.year.blockSignals(False);self.month.blockSignals(False)
            self.pages[2].month_changed();self.pages[6].month_changed();self.refresh()
            error_message(self,exc)
        self.navigate(self.stack.currentIndex())

    def navigate(self, index):
        self.stack.setCurrentIndex(index)
        self.nav_group.button(index).setChecked(True)
        self.update_navigation_icons()
        self.title.setText('Visão geral' if index == 0 else 'Contas a pagar e recebimentos' if index==2 else self.names[index])
        subtitles = ['Saiba quanto tem a pagar e quanto pode sobrar em cada quinzena.', 'Cada conta tem seu saldo e sua história.', 'Cadastre suas contas e seus recebimentos, inclusive valores agrupados.', 'Organize seus lançamentos do seu jeito.', 'Defina limites para suas despesas.', 'Planeje sua reserva e acompanhe cada depósito.', 'Entenda como seu dinheiro se movimenta.', 'Cuide dos seus dados e das suas cópias de segurança.', 'Organize sua sobra e acompanhe sua constância, sem movimentar as contas.']
        subtitles.append('Sua carteira, suas metas e o próximo aporte, com clareza.')
        self.subtitle.setText(subtitles[index] if index in (8,9) else subtitles[index] + '  •  ' + MONTHS[self.month.currentIndex()] + ' de ' + str(self.year.value()))
        for control in self.period_controls:control.setVisible(index not in (8,9))

    def refresh(self):
        self.recurrences.generate_through(self.period()[1])
        for page in self.pages:
            if hasattr(page, 'refresh'):
                page.refresh()
        if self.service.db.get_setting('last_daily_backup') == date.today().isoformat():
            self.notice.hide()
        self._last_period=(self.year.value(),self.month.currentIndex()+1)

    def new_entry(self, initial_kind=None, *, recurring=False):
        if not self.service.accounts(False):
            QMessageBox.information(self, 'Cadastre sua primeira conta', 'Abra Minhas contas e crie a conta que receberá o lançamento.')
            self.navigate(1)
            return
        if not self.service.categories(False):
            QMessageBox.information(self, 'Cadastre uma categoria', 'Abra Categorias e crie pelo menos uma categoria de receita ou despesa.')
            self.navigate(3)
            return
        dialog=EntryDialog(self.service, parent=self, initial_kind=initial_kind)
        if recurring:dialog.repetition.setCurrentIndex(dialog.repetition.findData('monthly'))
        if dialog.exec():
            self.refresh()
