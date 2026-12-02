"""Escolha local de ícones e cores, com prévia e rótulos acessíveis."""
import unicodedata
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QColorDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout, QWidget,
)
from horizonte.category_styles import (
    CATEGORY_ICONS, COLOR_PRESETS, DEFAULT_COLOR, DEFAULT_ICON, ICON_LABELS,
    normalize_color, validate_icon,
)
from horizonte.ui.icons import category_icon
from horizonte.ui.widgets import button, label


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(c))


def add_category_item(combo, category, text=None):
    combo.addItem(category_icon(category['icon_key'],category['color']),text or category['name'],category['id'])


def decorate_categories(widget, rows, categories, column, *, id_field='category_id'):
    lookup={r['id']:r for r in categories}
    widget.setIconSize(QSize(26,26))
    for index,row in enumerate(rows):
        category=lookup.get(row[id_field])
        item=widget.item(index,column)
        if category is not None and item is not None:
            item.setIcon(category_icon(category['icon_key'],category['color']))
            item.setToolTip(category['name']+' · '+ICON_LABELS[category['icon_key']])


class CategoryAppearance(QWidget):
    def __init__(self, category=None, parent=None):
        super().__init__(parent)
        self.icon_key=category['icon_key'] if category else DEFAULT_ICON
        self.color=category['color'] if category else DEFAULT_COLOR
        outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(12)
        preview=QFrame();preview.setObjectName('categoryPreview')
        line=QHBoxLayout(preview);line.setContentsMargins(14,12,14,12)
        self.preview_icon=QLabel();self.preview_icon.setFixedSize(44,44)
        line.addWidget(self.preview_icon)
        names=QVBoxLayout();names.setSpacing(3)
        self.preview_name=label(category['name'] if category else 'Sua categoria','categoryPreviewName')
        self.preview_name.setWordWrap(True)
        self.preview_note=label('','subtitle');names.addWidget(self.preview_name);names.addWidget(self.preview_note)
        line.addLayout(names,1);outer.addWidget(preview)
        outer.addWidget(label('Escolha um ícone','eyebrow'))
        self.search=QLineEdit();self.search.setPlaceholderText('Buscar: remédio, academia, casa…')
        self.search.setAccessibleName('Buscar ícones de categoria');outer.addWidget(self.search)
        self.icons=QListWidget();self.icons.setObjectName('iconPicker')
        self.icons.setViewMode(QListView.ViewMode.IconMode);self.icons.setResizeMode(QListView.ResizeMode.Adjust)
        self.icons.setMovement(QListView.Movement.Static);self.icons.setWrapping(True)
        self.icons.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.icons.setIconSize(QSize(32,32));self.icons.setGridSize(QSize(104,73));self.icons.setSpacing(3)
        self.icons.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.icons.setWordWrap(True);self.icons.setUniformItemSizes(True)
        self.icons.setMinimumWidth(300);self.icons.setFixedHeight(190)
        self.icons.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.icons.setAccessibleName('Ícones disponíveis para a categoria')
        self.terms={key:fold(title+' '+keywords) for key,title,keywords in CATEGORY_ICONS}
        for key,title,_ in CATEGORY_ICONS:
            item=QListWidgetItem(category_icon(key,self.color,32),title)
            item.setData(Qt.ItemDataRole.UserRole,key);item.setToolTip(title)
            self.icons.addItem(item)
            if key==self.icon_key:self.icons.setCurrentItem(item)
        outer.addWidget(self.icons)
        self.no_results=label('Nenhum ícone encontrado. Tente outro nome.','subtitle')
        self.no_results.hide();outer.addWidget(self.no_results)
        outer.addWidget(label('Escolha uma cor','eyebrow'))
        palette=QGridLayout();palette.setHorizontalSpacing(8);palette.setVerticalSpacing(8)
        self.swatch_group=QButtonGroup(self);self.swatches={}
        for index,(title,color) in enumerate(COLOR_PRESETS):
            swatch=QPushButton();swatch.setCheckable(True);swatch.setFixedSize(29,29)
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            swatch.setAccessibleName(title+' '+color);swatch.setToolTip(title+' · '+color)
            fg='#101820' if QColor(color).lightnessF()>.6 else '#FFFFFF'
            swatch.setStyleSheet(f'QPushButton {{background:{color};color:{fg};padding:0;border:2px solid transparent;border-radius:8px;}} QPushButton:checked {{border:2px solid {fg};}}')
            swatch.clicked.connect(lambda checked=False,value=color:self.choose_color(value))
            self.swatch_group.addButton(swatch);self.swatches[color]=swatch;palette.addWidget(swatch,index//8,index%8)
        palette.setColumnStretch(8,1);outer.addLayout(palette)
        custom=QHBoxLayout();self.hex=QLineEdit(self.color);self.hex.setMaxLength(7);self.hex.setMaximumWidth(115)
        self.hex.setAccessibleName('Código da cor da categoria');self.hex.setPlaceholderText('#2563EB')
        custom.addWidget(self.hex);custom.addWidget(button('Outra cor…',self.custom_color));custom.addStretch();outer.addLayout(custom)
        self.icons.currentItemChanged.connect(self.select_icon);self.search.textChanged.connect(self.filter_icons)
        self.hex.textChanged.connect(self.color_changed);self.refresh_preview()

    def set_name(self, text):
        self.preview_name.setText(text.strip() or 'Sua categoria')

    def filter_icons(self,text):
        query=fold(text.strip());visible=0
        for i in range(self.icons.count()):
            item=self.icons.item(i);hidden=query not in self.terms[item.data(Qt.ItemDataRole.UserRole)]
            item.setHidden(hidden);visible+=not hidden
        self.no_results.setVisible(not visible)

    def select_icon(self,current,previous=None):
        if current is not None:
            self.icon_key=current.data(Qt.ItemDataRole.UserRole);self.refresh_preview()

    def choose_color(self,color):
        self.hex.setText(normalize_color(color))

    def color_changed(self,text):
        try:self.color=normalize_color(text)
        except ValueError:return
        for i in range(self.icons.count()):
            item=self.icons.item(i);item.setIcon(category_icon(item.data(Qt.ItemDataRole.UserRole),self.color,32))
        self.refresh_preview()

    def refresh_preview(self):
        self.preview_icon.setPixmap(category_icon(self.icon_key,self.color,44).pixmap(44,44))
        self.preview_note.setText(ICON_LABELS[self.icon_key]+' · '+self.color)
        self.swatch_group.setExclusive(False)
        for value,swatch in self.swatches.items():
            selected=value==self.color;swatch.setChecked(selected);swatch.setText('✓' if selected else '')
        self.swatch_group.setExclusive(True)

    def custom_color(self):
        dialog=QColorDialog(QColor(self.color),self);dialog.setWindowTitle('Escolher cor da categoria')
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog,True)
        if dialog.exec():self.choose_color(dialog.selectedColor().name())

    def value(self):
        return validate_icon(self.icon_key),normalize_color(self.hex.text())
