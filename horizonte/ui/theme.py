"""Paletas completas compartilhadas por widgets, ícones e gráficos."""
from string import Template
from PySide6.QtWidgets import QApplication

LIGHT = dict(bg='#F3F5F9',surface='#ffffff',raised='#F8FAFD',text='#17243B',muted='#60718A',
    border='#E3E8F1',hover='#EDF2FB',pressed='#DFE9FB',accent='#2563eb',primary='#2563eb',
    primary_hover='#1d4ed8',on_primary='#ffffff',selected='#e7efff',selected_text='#1e4788',
    positive='#14785e',negative='#b63b52',hint='#edf3ff',hint_text='#355b92',
    warning='#fff4dd',warning_text='#835f1a',disabled='#edf1f7',disabled_text='#60738d',
    track='#e7edf6',scroll='#c2cfe1',tooltip='#142c52',tooltip_text='#ffffff',
    hero='#1D4ED8',hero_end='#396FEC',hero_border='#3B6DE5',hero_text='#FFFFFF',hero_muted='#FFFFFF',
    positive_bg='#EAF7F1',negative_bg='#FFF0F2',brand='#17243B',success_bg='#E7F6ED',success_text='#17623B',success_selected='#BFE7CF')
DARK = dict(bg='#0C1220',surface='#141E30',raised='#19263C',text='#EFF4FD',muted='#A5B4CC',
    border='#263650',hover='#1D2E49',pressed='#2b4264',accent='#90B4FF',primary='#2563eb',
    primary_hover='#1d4ed8',on_primary='#ffffff',selected='#253e63',selected_text='#e8f0ff',
    positive='#65ddb1',negative='#ff94a5',hint='#1b2f4e',hint_text='#b8d1ff',
    warning='#3c301b',warning_text='#ffda90',disabled='#1a263a',disabled_text='#899ab3',
    track='#25364f',scroll='#425875',tooltip='#e8eef8',tooltip_text='#142035',
    hero='#1D3763',hero_end='#214C8D',hero_border='#365D98',hero_text='#FFFFFF',hero_muted='#D2E2FF',
    positive_bg='#19382F',negative_bg='#3B2636',brand='#EFF4FD',success_bg='#173C30',success_text='#9CE7BC',success_selected='#25583F')
PALETTES={'light':LIGHT,'dark':DARK}

_TEMPLATE=Template("""
* { font-family: 'Segoe UI'; font-size: 14px; color: $text; }
QMainWindow, QDialog, QMessageBox { background: $bg; }
QWidget#sidebar { background: $surface; border-right: 1px solid $border; }
QFrame#topbar { background: $surface; border-bottom: 1px solid $border; }
QFrame#monthSelector { background: $raised; border: 1px solid $border; border-radius: 10px; }
QFrame#monthSelector QComboBox, QFrame#monthSelector QSpinBox { background: transparent; border: none; padding: 4px; }
QLabel#brand { color: $brand; font-size: 24px; font-weight: 700; }
QLabel#brandSub, QLabel#sideNote { color: $muted; font-size: 12px; }
QLabel#navSection { color: $muted; font-size: 10px; font-weight: 700; padding: 16px 12px 5px 12px; }
QLabel#workspace { color: $muted; font-size: 12px; }
QLabel#localBadge { color: $positive; background: $positive_bg; padding: 7px 11px; border-radius: 8px; font-size: 11px; font-weight: 600; }
QPushButton { background: $surface; border: 1px solid $border; border-radius: 9px; padding: 8px 13px; font-weight: 600; }
QPushButton:hover { background: $hover; border-color: $accent; }
QPushButton:pressed { background: $pressed; }
QPushButton:disabled, QPushButton#primary:disabled { color: $disabled_text; background: $disabled; border-color: $border; }
QPushButton#primary { background: $primary; color: $on_primary; border: 1px solid $primary; }
QPushButton#primary:hover { background: $primary_hover; }
QPushButton#danger { color: $negative; }
QPushButton#nav { text-align: left; background: transparent; color: $muted; border: 1px solid transparent; padding: 11px 12px; font-weight: 500; }
QPushButton#nav:checked { background: $selected; color: $accent; font-weight: 700; }
QPushButton#nav:hover { background: $hover; }
QFrame#segmented { background: $raised; border: 1px solid $border; border-radius: 10px; }
QPushButton#periodShortcut { background: transparent; border: 1px solid transparent; padding: 7px 17px; font-size: 13px; }
QPushButton#periodShortcut:checked { background: $primary; color: $on_primary; border-color: $primary; }
QPushButton#periodShortcut:hover:!checked { background: $hover; }
QPushButton#themeToggle, QPushButton#privateToggle, QPushButton#monthArrow { background: transparent; border-color: transparent; padding: 7px; }
QPushButton#themeToggle:hover, QPushButton#privateToggle:hover, QPushButton#monthArrow:hover { background: $hover; border-color: $border; }
QPushButton#quiet { background: transparent; border-color: transparent; color: $accent; padding: 6px 9px; font-size: 12px; }
QPushButton#quiet:hover { background: $hover; }
QPushButton#periodSelect { text-align: left; color: $text; background: transparent; border: none; padding: 2px 0; font-weight: 700; }
QLabel#title { font-size: 30px; font-weight: 700; color: $text; }
QLabel#subtitle { color: $muted; font-size: 13px; }
QLabel#section { font-size: 16px; font-weight: 700; color: $text; }
QLabel#eyebrow { color: $muted; font-size: 12px; font-weight: 600; }
QLabel#metric { font-size: 28px; font-weight: 700; color: $text; }
QLabel#positive { color: $positive; font-size: 28px; font-weight: 700; }
QLabel#negative { color: $negative; font-size: 28px; font-weight: 700; }
QLabel#metricIcon { background: $selected; border-radius: 9px; }
QLabel#metricIcon[tone="positive"] { background: $positive_bg; }
QLabel#metricIcon[tone="negative"] { background: $negative_bg; }
QLabel#forecast, QLabel#periodValue { color: $accent; font-size: 17px; font-weight: 700; }
QLabel#forecastNegative { color: $negative; font-size: 17px; font-weight: 700; }
QLabel#periodBadge { background: $selected; color: $accent; padding: 4px 8px; border-radius: 6px; font-size: 12px; font-weight: 700; }
QFrame#card, QFrame#filterBar { background: $surface; border: 1px solid $border; border-radius: 15px; }
QFrame#projectionCard { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 $hero,stop:1 $hero_end); border: 1px solid $hero_border; border-radius: 15px; }
QFrame#projectionCard QLabel#eyebrow, QFrame#projectionCard QLabel#subtitle { color: $hero_muted; }
QFrame#projectionCard QLabel#metric { color: $hero_text; }
QFrame#projectionCard QLabel#negative { color: #FFE0E5; }
QFrame#projectionCard QLabel#metricIcon { background: rgba(255,255,255,24); }
QLabel#metricIcon { background: $selected; border-radius: 9px; }
QLabel#metricIcon[tone="positive"] { background: $positive_bg; }
QLabel#metricIcon[tone="negative"] { background: $negative_bg; }
QFrame#periodBlock { background: $raised; border: 1px solid $border; border-radius: 12px; }
QFrame#periodBlock[selected="true"] { border-color: $accent; background: $selected; }
QFrame#divider { background: $border; min-height: 1px; max-height: 1px; border: none; }
QLabel#hint { background: $hint; color: $hint_text; border-radius: 8px; padding: 12px; }
QLabel#warning { background: $warning; color: $warning_text; border-radius: 8px; padding: 12px; }
QLabel#success { background: $success_bg; color: $success_text; border-radius: 8px; padding: 12px; }
QFrame#categoryPreview { background: $raised; border: 1px solid $border; border-radius: 10px; }
QLabel#categoryPreviewName { font-size: 17px; font-weight: 700; }
QListWidget#iconPicker { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 5px; outline: none; }
QListWidget#iconPicker::item { border: 1px solid transparent; border-radius: 8px; padding: 4px; color: $text; }
QListWidget#iconPicker::item:hover { background: $hover; }
QListWidget#iconPicker::item:selected { background: $selected; border-color: $accent; color: $selected_text; }
QPushButton#challengeDone, QPushButton#challengeDone:disabled { background: $success_bg; color: $success_text; border-color: $success_selected; }
QPushButton#challengeDone:hover { background: $success_selected; }
QLineEdit, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit { background: $surface; color: $text; border: 1px solid $border; border-radius: 7px; padding: 7px; min-height: 18px; selection-background-color: $primary; selection-color: $on_primary; }
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus { border: 1px solid $accent; }
QComboBox::drop-down, QDateEdit::drop-down { width: 23px; border: none; }
QComboBox QAbstractItemView { background-color: $surface; color: $text; selection-background-color: $primary; selection-color: $on_primary; border: 1px solid $border; outline: none; padding: 4px; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 5px 9px; }
QComboBox QAbstractItemView::item:selected { background-color: $primary; color: $on_primary; }
QComboBox:disabled, QDateEdit:disabled, QLineEdit:disabled { color: $disabled_text; background: $disabled; }
QCalendarWidget QWidget { background-color: $surface; color: $text; }
QCalendarWidget QToolButton { background: $raised; color: $text; padding: 5px; }
QCalendarWidget QAbstractItemView { background: $surface; color: $text; selection-background-color: $primary; selection-color: $on_primary; }
QTableWidget { background: $surface; color: $text; border: 1px solid $border; border-radius: 8px; gridline-color: $border; selection-background-color: $selected; selection-color: $selected_text; alternate-background-color: $raised; }
QTableWidget::item { padding: 9px; border: none; border-bottom: 1px solid $border; }
QTableWidget::item:hover { background: $hover; }
QHeaderView::section { background: $raised; border: none; border-bottom: 1px solid $border; color: $muted; font-size: 11px; font-weight: 600; padding: 11px 10px; }
QTableWidget#agenda { border: none; border-radius: 0; }
QMenu { background: $surface; color: $text; border: 1px solid $border; padding: 5px; }
QMenu::item { padding: 10px 20px; }
QMenu::item:selected { background: $primary; color: $on_primary; }
QMenu::item:disabled { color: $disabled_text; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: $bg; width: 9px; margin: 0; }
QScrollBar::handle:vertical { background: $scroll; min-height: 25px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: $bg; height: 9px; }
QScrollBar::handle:horizontal { background: $scroll; min-width: 25px; border-radius: 4px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: $raised; padding: 10px 16px; color: $muted; border: 1px solid transparent; border-radius: 8px; margin: 0 5px 10px 0; }
QTabBar::tab:selected { background: $selected; color: $accent; border: 1px solid $border; font-weight: 600; }
QTabBar::tab:hover { background: $hover; }
QCheckBox { color: $muted; spacing: 8px; font-size: 12px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QToolTip { background: $tooltip; color: $tooltip_text; padding: 6px; border: none; }
QDialogButtonBox QPushButton { min-width: 95px; }
QProgressBar { border: none; border-radius: 5px; background: $track; min-height: 10px; text-align: center; }
QProgressBar::chunk { background: $primary; border-radius: 5px; }
QProgressBar[completed="true"]::chunk { background: $positive; }
QProgressBar[overcommitted="true"]::chunk { background: $negative; }
""")
STYLE=_TEMPLATE.substitute(LIGHT)


def colors():
    app=QApplication.instance()
    return PALETTES.get(app.property('horizonte_theme') if app else 'light',LIGHT)


def apply_theme(app,mode='light'):
    from PySide6.QtGui import QColor,QPalette
    mode=mode if mode in PALETTES else 'light'
    c=PALETTES[mode]
    app.setStyle('Fusion')
    palette=QPalette()
    for role,key in {
        QPalette.ColorRole.Window:'bg',QPalette.ColorRole.WindowText:'text',
        QPalette.ColorRole.Base:'surface',QPalette.ColorRole.AlternateBase:'raised',
        QPalette.ColorRole.Text:'text',QPalette.ColorRole.Button:'surface',
        QPalette.ColorRole.ButtonText:'text',QPalette.ColorRole.Highlight:'primary',
        QPalette.ColorRole.HighlightedText:'on_primary',QPalette.ColorRole.ToolTipBase:'tooltip',
        QPalette.ColorRole.ToolTipText:'tooltip_text',QPalette.ColorRole.PlaceholderText:'muted',
        QPalette.ColorRole.Light:'border',QPalette.ColorRole.Midlight:'raised',
        QPalette.ColorRole.Mid:'border',QPalette.ColorRole.Dark:'bg',
        QPalette.ColorRole.Link:'accent',QPalette.ColorRole.LinkVisited:'accent',
    }.items():palette.setColor(role,QColor(c[key]))
    for role in (QPalette.ColorRole.Text,QPalette.ColorRole.WindowText,QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled,role,QColor(c['disabled_text']))
    app.setProperty('horizonte_theme',mode)
    app.setPalette(palette)
    app.setStyleSheet(_TEMPLATE.substitute(c))
    for widget in app.topLevelWidgets():widget.update()
