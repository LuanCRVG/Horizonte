"""Área independente de orientação e constância, sem modificar o Resumo."""
from datetime import date
import sqlite3
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout
from horizonte.services.planning import PlanningService
from horizonte.ui.widgets import label,date_edit,date_text,ReadableComboBox,button,display_date
from horizonte.ui.surplus import SurplusPanel
from horizonte.ui.savings import SavingsPanel
from horizonte.ui.dialogs import error_message


class SavingsPlanningPage(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.service=PlanningService(window.service)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(16)
        note=label('Uma área só para organizar a sobra e acompanhar seu hábito. O mês e a quinzena abaixo são próprios desta tela; os filtros, saldos e lançamentos do restante do sistema ficam preservados.','subtitle')
        note.setWordWrap(True);layout.addWidget(note)
        initial=window.service.db.get_setting('savings_reference',window.period()[0])
        try:date.fromisoformat(initial)
        except (ValueError,TypeError):initial=window.period()[0]
        self.reference=date_edit(initial);self.reference.setDisplayFormat('MM/yyyy');self.reference.setAccessibleName('Mês para guardar e aproveitar')
        self.half=ReadableComboBox();self.half.addItem('1ª quinzena · até dia 15','15');self.half.addItem('2ª quinzena · dia 16 ao fim','30')
        self.half.setAccessibleName('Quinzena para sugestão e registro')
        saved=window.service.db.get_setting('savings_half','15');self.half.setCurrentIndex(max(0,self.half.findData(saved)))
        controls=QHBoxLayout();controls.addWidget(label('Mês'));controls.addWidget(self.reference);controls.addWidget(label('Quinzena'));controls.addWidget(self.half,1)
        layout.addLayout(controls)
        self.period_note=label('','hint');self.period_note.setWordWrap(True);layout.addWidget(self.period_note)
        self.surplus=SurplusPanel(window.service.db,self.refresh);layout.addWidget(self.surplus.widget)
        self.savings=SavingsPanel(window);layout.addWidget(self.savings.widget)
        self.reference.dateChanged.connect(self.selection_changed);self.half.currentIndexChanged.connect(self.selection_changed)

    def selection_changed(self,*_):
        try:
            db=self.window.service.db
            with db.transaction():
                db.set_setting('savings_reference',date_text(self.reference)[:7]+'-01')
                db.set_setting('savings_half',self.half.currentData())
            self.refresh()
        except (ValueError,sqlite3.Error) as exc:error_message(self,exc)

    def refresh(self):
        reference=date_text(self.reference)[:7]+'-01';scope=self.half.currentData()
        data=self.service.overview(reference,scope=scope,linked=False,generate=False)
        title=('1ª quinzena' if scope=='15' else '2ª quinzena')+' · '+display_date(data['start'])+' a '+display_date(data['cutoff'])
        self.period_note.setText(title+' · Todas as contas · sem carregar a outra quinzena')
        self.surplus.refresh(data['projected'],title)
        self.savings.refresh(data,scope,draft_pending=self.surplus.is_dirty())
