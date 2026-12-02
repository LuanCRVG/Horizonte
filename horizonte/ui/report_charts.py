from PySide6.QtCore import QRectF,QPointF,Qt
from PySide6.QtGui import QColor,QPainter,QPen,QPainterPath
from PySide6.QtWidgets import QWidget
from horizonte.ui.privacy import brl
from horizonte.ui.theme import colors


class MonthlyChart(QWidget):
    COLORS=['#178267','#bf485c','#78b9a6','#e9a9b3']
    KEYS=['income_paid','expense_paid','income_pending','expense_pending']
    def __init__(self):
        super().__init__();self.values=();self.setMinimumHeight(235)

    def set_values(self,values):
        self.values=values
        self.setToolTip('\n'.join(r['reference']+': '+', '.join(title+' '+brl(r[key]) for title,key in zip(('Recebido','Pago','A receber','A pagar'),self.KEYS)) for r in values))
        self.update()

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i,(title,color) in enumerate(zip(('Recebido','Pago','A receber','A pagar'),self.COLORS)):
            x=i*130;p.fillRect(QRectF(x,7,10,10),QColor(color));p.setPen(QColor(colors()['text']));p.drawText(QRectF(x+16,0,110,25),title)
        highest=max([r[k] for r in self.values for k in self.KEYS]+[0])
        if not highest:
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Nenhum valor nos filtros selecionados.');return
        left,bottom=90,self.height()-35
        height=max(1,bottom-48);width=max(1,self.width()-left-12)
        p.setPen(QColor(colors()['border']));p.drawLine(left,bottom,self.width()-12,bottom)
        p.setPen(QColor(colors()['muted']));p.drawText(QRectF(0,38,82,25),Qt.AlignmentFlag.AlignRight,brl(highest))
        p.drawText(QRectF(0,bottom-14,82,25),Qt.AlignmentFlag.AlignRight,'R$ 0,00')
        step=width/max(1,len(self.values))
        for i,row in enumerate(self.values):
            x=left+i*step
            p.setPen(Qt.PenStyle.NoPen)
            for j,key in enumerate(self.KEYS):
                h=row[key]*height/highest
                p.setBrush(QColor(self.COLORS[j]));p.drawRoundedRect(QRectF(x+j*step*.2,bottom-h,step*.15,h),2,2)
            p.setPen(QColor(colors()['text']))
            p.drawText(QRectF(x-2,bottom+7,step,23),Qt.AlignmentFlag.AlignLeft,row['reference'][5:7]+'/'+row['reference'][2:4])


class BalanceChart(QWidget):
    def __init__(self):
        super().__init__();self.values=();self.setMinimumHeight(235)

    def set_values(self,values):
        self.values=values;self.setToolTip('\n'.join(d+': '+brl(v) for d,v in values));self.update()

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(QColor(colors()['text']))
        if not self.values:
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Sem posições de saldo no período.');return
        p.drawText(QRectF(0,0,self.width(),26),Qt.AlignmentFlag.AlignRight,'Última posição: '+brl(self.values[-1][1]))
        low=min([v for _,v in self.values]+[0]);high=max([v for _,v in self.values]+[0]);spread=max(1,high-low)
        left,bottom=92,self.height()-36;height=bottom-45;width=max(1,self.width()-left-18)
        p.setPen(QColor(colors()['muted']))
        p.drawText(QRectF(0,35,84,25),Qt.AlignmentFlag.AlignRight,brl(high))
        p.drawText(QRectF(0,bottom-15,84,25),Qt.AlignmentFlag.AlignRight,brl(low))
        path=QPainterPath()
        for i,(cutoff,value) in enumerate(self.values):
            x=left+i*width/max(1,len(self.values)-1);y=bottom-(value-low)*height/spread
            if i==0:path.moveTo(x,y)
            else:path.lineTo(x,y)
            if i==len(self.values)-1 or i%max(1,(len(self.values)+4)//5)==0:
                p.drawText(QRectF(x-20,bottom+8,55,22),Qt.AlignmentFlag.AlignCenter,cutoff[8:10]+'/'+cutoff[5:7])
        p.setPen(QPen(QColor(colors()['accent']),2.5));p.drawPath(path)
        if len(self.values)==1:p.drawEllipse(QPointF(left,bottom-(self.values[0][1]-low)*height/spread),3,3)
