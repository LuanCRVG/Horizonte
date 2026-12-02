"""Constância de guardar por quinzena; registros declarados, separados das contas."""
import sqlite3
from datetime import date
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QDialog, QFormLayout, QHBoxLayout, QVBoxLayout, QProgressBar, QWidget
from horizonte.money import cents,number
from horizonte.ui.privacy import brl
from horizonte.services.savings import SavingsService, progress
from horizonte.services.surplus import SurplusService
from horizonte.ui.widgets import card, label, button, MoneyEdit, Metric, ReadableComboBox
from horizonte.ui.dialogs import error_message
from horizonte.ui.confirmations import question
from horizonte.ui.theme import colors


class SavingsChart(QWidget):
    def __init__(self):
        super().__init__(); self.rows=[]; self.setMinimumHeight(120)

    def set_rows(self, rows):
        self.rows=rows[-6:]; self.setMinimumHeight(max(100,len(self.rows)*60+28)); self.update()
        self.setToolTip('\n'.join(f"{r['reference_month'][:7]} · {r['half']}ª: sugerido {brl(r['planned_cents'])}, guardado {brl(r['saved_cents'])}" for r in self.rows))

    def paintEvent(self, event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.rows:
            p.setPen(QColor(colors()['muted'])); p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Seu gráfico aparece após o primeiro registro.'); return
        high=max(max(r['planned_cents'],r['saved_cents']) for r in self.rows)
        left,width=100,max(30,self.width()-275)
        for i,r in enumerate(self.rows):
            y=i*60+5; p.setPen(QColor(colors()['text']))
            p.drawText(QRectF(0,y,94,40),Qt.AlignmentFlag.AlignVCenter,f"{r['reference_month'][5:7]}/{r['reference_month'][2:4]} · {r['half']}ª")
            for offset,value,color,title in [(0,r['planned_cents'],colors()['accent'],'Plano'),(20,r['saved_cents'],'#16a078','Guardado')]:
                p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(colors()['track'])); p.drawRoundedRect(QRectF(left,y+offset+4,width,10),4,4)
                p.setBrush(QColor(color)); p.drawRoundedRect(QRectF(left,y+offset+4,max(0,value*width/high),10),4,4)
                p.setPen(QColor(colors()['muted'])); p.drawText(QRectF(left+width+10,y+offset,160,20),Qt.AlignmentFlag.AlignVCenter,title+' '+brl(value))


class SavingsPanel:
    def __init__(self, window):
        self.window=window; self.service=SavingsService(window.service.db)
        self.widget,self.layout=card('Seu hábito de guardar')
        note=label('Marque quanto da parte sugerida para guardar/investir você conseguiu separar. A parte livre continua livre.','subtitle')
        note.setWordWrap(True); self.layout.addWidget(note)
        self.current=label('','hint'); self.current.setWordWrap(True); self.layout.addWidget(self.current)
        actions=QHBoxLayout(); self.all_button=button('Guardei tudo',lambda:self.record(True),True)
        self.partial_button=button('Registrar outro valor',lambda:self.record(False))
        self.remove_button=button('Excluir registro',self.remove)
        for b in (self.all_button,self.partial_button,self.remove_button):actions.addWidget(b)
        actions.addStretch(); self.layout.addLayout(actions)
        self.status=label('','subtitle'); self.status.setWordWrap(True); self.layout.addWidget(self.status)
        metrics=QHBoxLayout(); self.saved=Metric('TOTAL INFORMADO COMO GUARDADO','Soma dos registros de quinzenas','positive')
        metrics.addWidget(self.saved); self.level=label('','section'); self.level.setWordWrap(True); metrics.addWidget(self.level,1); self.layout.addLayout(metrics)
        self.xp=QProgressBar(); self.xp.setRange(0,300); self.layout.addWidget(self.xp)
        self.chart=SavingsChart(); self.layout.addWidget(self.chart)
        self.history=QHBoxLayout(); self.layout.addLayout(self.history)
        self.history_select=ReadableComboBox();self.history.addWidget(self.history_select,1)
        self.history.addWidget(button('Corrigir registro anterior',self.edit_history))
        self.context=None; self.row=None

    def refresh(self, data, scope, account_id=None, *, draft_pending=False):
        self.context=(data,scope,account_id)
        rows=self.service.all(); stats=progress(rows)
        reference=data['cutoff'][:7]+'-01'; half=1 if scope=='15' else 2
        self.row=next((r for r in rows if r['reference_month']==reference and r['half']==half),None) if scope in ('15','30') else None
        target=self.row['planned_cents'] if self.row else SurplusService(self.service.db).suggest(data['projected'])['reserve']
        started=reference[:8]+('01' if half==1 else '16')<=date.today().isoformat()
        enabled=started and not draft_pending and (self.row is not None or target>0)
        self.all_button.setEnabled(enabled); self.partial_button.setEnabled(enabled); self.remove_button.setVisible(self.row is not None)
        if draft_pending:
            message='Salve e confirme os percentuais, ou descarte a prévia, antes de registrar quanto guardou.'
        elif not started:message='O registro fica disponível quando esta quinzena começar.'
        elif self.row:
            ratio=(min(self.row['saved_cents'],target)*10000+target//2)//target
            message=f"Registrado: {brl(self.row['saved_cents'])} de {brl(target)} para guardar ({ratio//100},{ratio%100:02d}%). "+('Plano cumprido!' if self.row['saved_cents']>=target else 'Cada parte guardada conta. Você pode atualizar o total.')
        elif target<=0:message='Sem valor sugerido para guardar nesta seleção. O histórico permanece disponível.'
        else:message=f"Nesta quinzena, a parte sugerida para guardar é {brl(target)}. Quanto você conseguiu?"
        self.current.setText(message)
        self.saved.set_value(stats['saved'])
        percent=(stats['credited']*10000+stats['planned']//2)//stats['planned'] if stats['planned'] else 0
        self.level.setText(f"Nível {stats['level']} · Constância\n{stats['completed']} de {len(rows)} quinzenas com plano cumprido\nCumprimento nos registros: {percent//100},{percent%100:02d}%")
        self.xp.setValue(stats['level_progress']); self.xp.setFormat(f"{stats['level_progress']} / 300 pontos · faltam {stats['next_xp']} para o próximo nível")
        self.status.setText('Até 100 pontos por quinzena, proporcionais ao plano cumprido. O valor informado é o total da quinzena; editar substitui, não soma. A referência original fica preservada. Não movimenta contas nem é saldo de investimentos.')
        self.chart.set_rows(rows)
        chosen=self.history_select.currentData();self.history_select.clear()
        for row in reversed(rows):self.history_select.addItem(f"{row['reference_month'][5:7]}/{row['reference_month'][:4]} · {row['half']}ª quinzena",row['id'])
        self.history_select.setCurrentIndex(max(0,self.history_select.findData(chosen)))

    def edit_history(self):
        if self.history_select.currentData() is not None:self.edit(dict(self.service.get(self.history_select.currentData())))

    def record(self, all_saved):
        data,scope,_=self.context
        target=self.row['planned_cents'] if self.row else SurplusService(self.service.db).suggest(data['projected'])['reserve']
        if all_saved:self.save(target,self.row)
        else:self.edit(self.row)

    def edit(self, row):
        dialog=QDialog(self.widget); dialog.setWindowTitle('Quanto consegui guardar'); layout=QVBoxLayout(dialog)
        form=QFormLayout(); value=MoneyEdit(number(row['saved_cents']) if row else '0,00')
        form.addRow('Total guardado nesta quinzena (R$)',value); layout.addLayout(form)
        hint=label('Informe inclusive zero se não conseguiu. Este total substitui o registro anterior; não cria transferência. A referência para guardar fica preservada.','subtitle')
        hint.setWordWrap(True); layout.addWidget(hint)
        actions=QHBoxLayout()
        def submit():
            try:
                if self.save(cents(value.text()),row):dialog.accept()
            except ValueError as exc:error_message(dialog,exc)
        actions.addWidget(button('Salvar registro',submit,True)); actions.addWidget(button('Cancelar',dialog.reject)); layout.addLayout(actions); dialog.exec()

    def save(self, value, row):
        try:
            data,scope,_=self.context
            self.service.save(data['cutoff'][:7]+'-01',1 if scope=='15' else 2,data['projected'],SurplusService(self.service.db).percent(),value,
                              ident=row['id'] if row else None,expected_revision=row['revision'] if row else None)
            self.window.refresh(); return True
        except (ValueError,sqlite3.Error) as exc:error_message(self.widget,exc); return False

    def remove(self):
        if self.row and question(self.widget,'Excluir registro','Excluir somente este registro do hábito? As contas e transferências serão preservadas.') is True:
            try:self.service.remove(self.row['id'],expected_revision=self.row['revision']); self.window.refresh()
            except (ValueError,sqlite3.Error) as exc:error_message(self.widget,exc)
