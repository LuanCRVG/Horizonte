from datetime import date
from PySide6.QtCore import QDate, Qt, QRectF, QEvent
from PySide6.QtGui import QColor, QPainter, QPen,QFont,QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView, QDateEdit, QFrame, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QHBoxLayout, QWidget,QComboBox,QStyledItemDelegate,QSizePolicy,QStyleOptionViewItem,QStyle,QApplication,QLineEdit,
)
from horizonte.money import cents,number
from horizonte.ui.privacy import brl
from horizonte.ui.theme import colors


class MoneyEdit(QLineEdit):
    def __init__(self, text='', parent=None, *, signed=False):
        super().__init__(text, parent)
        self.signed = signed
        from horizonte.ui.privacy import active
        if active():self.setEchoMode(QLineEdit.EchoMode.Password)
        self.editingFinished.connect(self.format_amount)

    def format_amount(self):
        if not self.text().strip():
            return
        try:
            formatted = number(cents(self.text(), signed=self.signed))
        except ValueError:
            return  # Mantém o texto para correção; salvar apresenta a validação.
        if formatted != self.text():
            self.setText(formatted)


class ReadableComboBox(QComboBox):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setItemDelegate(QStyledItemDelegate(self))
        self.setMaxVisibleItems(12)


class CashDirectionDelegate(QStyledItemDelegate):
    """Sinalização da agenda por texto e cor, acompanhando a paleta ativa."""
    def paint(self,painter,option,index):
        background=QStyleOptionViewItem(option);self.initStyleOption(background,index)
        text=background.text;background.text=''
        style=option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem,background,painter,option.widget)
        foreground=QColor(colors()['positive' if text in ('A receber','Receita') else 'negative'])
        if option.state & QStyle.StateFlag.State_Selected:foreground=QColor(colors()['selected_text'])
        tint=QColor(foreground);tint.setAlpha(25)
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pill=QRectF(option.rect).adjusted(7,9,-7,-9)
        painter.setPen(Qt.PenStyle.NoPen);painter.setBrush(tint);painter.drawRoundedRect(pill,7,7)
        painter.setPen(foreground);painter.drawText(pill,Qt.AlignmentFlag.AlignCenter,text);painter.restore()


def label(text, role=None):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        w.setObjectName(role)
    return w


def button(text, callback, primary=False):
    w = QPushButton(text)
    if primary:
        w.setObjectName('primary')
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(callback)
    return w


def date_edit(value=None):
    value = value or date.today().isoformat()
    w = QDateEdit(QDate.fromString(value, 'yyyy-MM-dd'))
    w.setDisplayFormat('dd/MM/yyyy')
    w.setCalendarPopup(True)
    w.setDateRange(QDate(1900, 1, 1), QDate(9999, 12, 31))
    return w


def date_text(widget):
    return widget.date().toString('yyyy-MM-dd')


def display_date(value):
    return QDate.fromString(value, 'yyyy-MM-dd').toString('dd/MM/yyyy') if value else '—'


class DataTable(QTableWidget):
    """Uma seleção vazia tem uma explicação em vez de uma área em branco."""
    def paintEvent(self,event):
        super().paintEvent(event)
        if self.rowCount() or self.viewport().height()<85:return
        p=QPainter(self.viewport());p.setRenderHint(QPainter.RenderHint.Antialiasing)
        from horizonte.ui.icons import icon
        center=self.viewport().rect().center()
        p.drawPixmap(center.x()-14,center.y()-39,icon('inbox',28,color=colors()['muted']).pixmap(28,28))
        p.setPen(QColor(colors()['muted']))
        p.drawText(QRectF(12,center.y()+1,self.viewport().width()-24,24),Qt.AlignmentFlag.AlignCenter,'Nenhum item nesta seleção')


def table(headers):
    w = DataTable(0, len(headers))
    w.setHorizontalHeaderLabels(headers)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(46)
    w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    w.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    w.setAlternatingRowColors(True)
    w.setShowGrid(False)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    w.horizontalHeader().setStretchLastSection(True)
    return w


def fill_table(widget, rows):
    widget.setSortingEnabled(False)
    widget.setRowCount(len(rows))
    for r, (ident, values) in enumerate(rows):
        for c, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            item.setData(Qt.ItemDataRole.UserRole, ident)
            if str(value).lstrip('+-− ').startswith('R$'):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            widget.setItem(r, c, item)


def selected_id(widget):
    row = widget.currentRow()
    return widget.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 and widget.item(row, 0) else None


def card(title=None):
    w = QFrame()
    w.setObjectName('card')
    layout = QVBoxLayout(w)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    if title:
        layout.addWidget(label(title, 'section'))
    return w, layout


class MoneyLabel(QLabel):
    """Mantém valores grandes inteiros e legíveis sem alargar o painel."""
    def __init__(self,text,role):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText);self.setObjectName(role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.preferred_size=28

    def setText(self,text):
        super().setText(text);self.fit_text()

    def resizeEvent(self,event):
        super().resizeEvent(event);self.fit_text()

    def fit_text(self):
        font=QFont(self.font());size=self.preferred_size
        while size>14:
            font.setPixelSize(size)
            if QFontMetrics(font).horizontalAdvance(self.text())<=self.contentsRect().width():break
            size-=1
        style=f'font-size: {size}px;'
        if self.styleSheet()!=style:self.setStyleSheet(style)


class Metric(QFrame):
    def __init__(self, title, note, role='metric', *, icon_name=None):
        super().__init__()
        self.setObjectName('card')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 17, 20, 17)
        layout.setSpacing(9)
        self.heading=label(title, 'eyebrow')
        self.heading.setWordWrap(True)
        top=QHBoxLayout();top.setSpacing(8);top.addWidget(self.heading,1)
        self.symbol=label('','metricIcon');self.symbol.setFixedSize(32,32)
        self.symbol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.symbol.setProperty('tone',role)
        self.icon_name=icon_name or ('arrow_in' if role=='positive' else 'arrow_out' if role=='negative' else 'wallet')
        top.addWidget(self.symbol);layout.addLayout(top)
        self.value = MoneyLabel('R$ 0,00', role)
        self.value.setMinimumHeight(34)
        layout.addWidget(self.value)
        self.note=label(note, 'subtitle')
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.refresh_icon()

    def refresh_icon(self):
        from horizonte.ui.icons import icon
        hero=self.objectName()=='projectionCard'
        c=colors();role=self.symbol.property('tone')
        color=c['hero_text'] if hero else c.get(role,c['accent'])
        self.symbol.setPixmap(icon(self.icon_name,19,color=color).pixmap(19,19))

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.PaletteChange and hasattr(self,'symbol'):self.refresh_icon()

    def set_value(self, value):
        self.value.setText(brl(value))
        self.value.setToolTip(brl(value))


class ExpenseBars(QWidget):
    """Barras sem QtCharts: menos dependências e legendas sempre visíveis."""
    COLORS = ['#3974e6', '#7299ed', '#9cb7f2', '#b9cbf5', '#d2dff9']

    def __init__(self):
        super().__init__()
        self.values = []
        self.category_colors = {}
        self.setMinimumHeight(185)

    def set_values(self, values, category_colors=None):
        self.values = values[:5]
        self.category_colors = category_colors or {}
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.values:
            p.setPen(QColor(colors()['muted']))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'Suas despesas realizadas aparecerão aqui.\nCadastre um lançamento para começar.')
            return
        max_value = max(v for _, v in self.values)
        for i, (name, value) in enumerate(self.values):
            y = i * 39
            p.setPen(QColor(colors()['muted']))
            p.drawText(QRectF(0, y, self.width() - 112, 19), Qt.AlignmentFlag.AlignLeft, p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, max(20, self.width() - 120)))
            p.drawText(QRectF(self.width() - 112, y, 112, 19), Qt.AlignmentFlag.AlignRight, brl(value))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(colors()['track']))
            p.drawRoundedRect(QRectF(0, y + 23, self.width(), 7), 3, 3)
            p.setBrush(QColor(self.category_colors.get(name,self.COLORS[i])))
            p.drawRoundedRect(QRectF(0, y + 23, self.width() * value / max_value, 7), 3, 3)
