"""Orientação simples, independente dos desafios e sem movimentação financeira."""
import sqlite3
from decimal import Decimal
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout
from horizonte.ui.privacy import brl
from horizonte.services.surplus import SurplusService, allocation
from horizonte.ui.confirmations import question
from horizonte.ui.dialogs import error_message
from horizonte.ui.widgets import Metric, card, label, button


class SurplusPanel:
    def __init__(self, db, on_change=None):
        self.on_change = on_change
        self.service = SurplusService(db)
        self.widget, layout = card('Sua sobra: guardar e aproveitar')
        intro = label('Uma sugestão para criar o hábito: guardar/investir 60% e deixar 40% para gastar livremente. Você pode ajustar.', 'subtitle')
        intro.setWordWrap(True); layout.addWidget(intro)
        self.context = label('', 'hint'); self.context.setWordWrap(True); layout.addWidget(self.context)
        values = QHBoxLayout()
        self.reserve = Metric('GUARDAR / INVESTIR', 'Para construir sua tranquilidade', 'positive',icon_name='bank')
        self.fun = Metric('GASTAR LIVREMENTE', 'Para aproveitar sem culpa',icon_name='coffee')
        values.addWidget(self.reserve, 1); values.addWidget(self.fun, 1); layout.addLayout(values)
        controls = QHBoxLayout()
        self.reserve_percent, self.fun_percent = QDoubleSpinBox(), QDoubleSpinBox()
        for title, control in [('Guardar/investir', self.reserve_percent), ('Gastar livremente', self.fun_percent)]:
            control.setRange(0, 100); control.setDecimals(2); control.setSuffix(' %')
            control.setKeyboardTracking(False); control.setAccessibleName(title+' em percentual')
            controls.addWidget(label(title)); controls.addWidget(control)
        controls.addStretch(); layout.addLayout(controls)
        actions=QHBoxLayout()
        self.save_button=button('Salvar percentuais',self.save,True)
        self.discard_button=button('Descartar alterações',self.discard)
        actions.addWidget(self.save_button);actions.addWidget(self.discard_button);actions.addStretch();layout.addLayout(actions)
        self.draft_note=label('','hint');self.draft_note.setWordWrap(True);layout.addWidget(self.draft_note)
        self.status = label('', 'subtitle'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.reserve_percent.valueChanged.connect(lambda: self.changed(False))
        self.fun_percent.valueChanged.connect(lambda: self.changed(True))
        self.loading = False; self.available = 0; self.period = ''
        self.saved_bps=None;self.draft_bps=None

    def changed(self, from_fun):
        if self.loading:
            return
        control = self.fun_percent if from_fun else self.reserve_percent
        bps = int(Decimal(str(control.value()))*100)
        self.draft_bps=10000-bps if from_fun else bps
        if self.on_change:self.on_change()
        else:self.refresh(self.available, self.period)

    def is_dirty(self):
        return self.draft_bps is not None and self.draft_bps!=self.saved_bps

    def save(self):
        self.reserve_percent.interpretText();self.fun_percent.interpretText()
        if not self.is_dirty():return
        reserve=self.draft_bps
        text=f"Salvar {reserve//100},{reserve%100:02d}% para guardar/investir e {(10000-reserve)//100},{(10000-reserve)%100:02d}% para gastar livremente? Os registros anteriores serão preservados."
        if question(self.widget,'Confirmar novos percentuais',text) is not True:return
        try:self.service.save_percent(reserve)
        except (ValueError,sqlite3.Error) as exc:error_message(self.widget,exc);return
        if self.on_change:self.on_change()
        else:self.refresh(self.available,self.period)

    def discard(self):
        self.draft_bps=self.service.percent()
        if self.on_change:self.on_change()
        else:self.refresh(self.available,self.period)

    def refresh(self, available, period):
        self.available, self.period = available, period
        saved=self.service.percent()
        if self.saved_bps!=saved:self.saved_bps=saved;self.draft_bps=saved
        result = allocation(available,self.draft_bps)
        self.loading = True
        try:
            self.reserve_percent.setValue(result['reserve_bps']/100)
            self.fun_percent.setValue(result['fun_bps']/100)
        finally:
            self.loading = False
        self.reserve.set_value(result['reserve']); self.fun.set_value(result['fun'])
        dirty=self.is_dirty()
        self.save_button.setEnabled(True);self.discard_button.setEnabled(True)
        self.draft_note.setText('Prévia não salva. Clique em Salvar percentuais e confirme para aplicar.' if dirty else 'Percentuais salvos. Alterações exigem Salvar percentuais e confirmação.')
        self.context.setText(period+' · Sobra da seleção: '+brl(available))
        if result['status'] == 'zero':
            message = 'Este período está sem sobra para dividir. Guardar e gastar livremente ficam em R$ 0,00.'
        elif result['status'] == 'negative':
            message = f"Faltam {brl(result['deficit'])} para fechar este período. Os dois destinos ficam em R$ 0,00."
        else:
            message = f"Guarde primeiro {brl(result['reserve'])} e aproveite {brl(result['fun'])} com tranquilidade."
        self.status.setText(message+' Usa os lançamentos cadastrados da quinzena escolhida nesta tela. É uma sugestão independente: nenhum dinheiro é movimentado.')
