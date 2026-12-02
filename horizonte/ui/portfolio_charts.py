"""Gráficos locais do patrimônio e da distribuição, com máscara de privacidade."""
import math
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor,QPainter,QPen,QFontMetrics
from PySide6.QtWidgets import QWidget,QGridLayout,QHBoxLayout
from horizonte.investments import CLASSES,CLASS_COLORS,split_cents
from horizonte.services.portfolio_history import PortfolioHistory
from horizonte.ui.widgets import card,label,ReadableComboBox
from horizonte.ui.privacy import active,brl
from horizonte.ui.theme import colors


class WealthChart(QWidget):
    def __init__(self):super().__init__();self.rows=[];self.setMinimumHeight(300)
    def set_rows(self,rows):self.rows=rows;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);pal=colors();p.setPen(QColor(pal['muted']))
        if active() or not self.rows:
            p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Valores ocultos' if active() else 'O histórico começa com as referências registradas no Horizonte.');return
        maximum=max([r[k] or 0 for r in self.rows for k in ('cost','value')]+[1])
        left=min(150,max(85,QFontMetrics(p.font()).horizontalAdvance(brl(maximum))+9));bottom=self.height()-35;top=24;plot=max(1,self.width()-left-10)
        for i in range(5):
            y=bottom-(bottom-top)*i/4;p.setPen(QColor(pal['border']));p.drawLine(left,int(y),self.width()-6,int(y))
            p.setPen(QColor(pal['muted']));p.drawText(QRectF(0,y-10,left-8,21),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,brl(maximum*i//4))
        span=plot/len(self.rows)
        for i,r in enumerate(self.rows):
            center=left+(i+.5)*span;width=min(150,span*.68);cost=r['cost'];value=r['value']
            if cost is not None:
                height=(bottom-top)*cost/maximum;p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(pal['positive']))
                p.drawRoundedRect(QRectF(center-width/2,bottom-height,width,height),5,5)
            if value is not None and cost is not None:
                y1=bottom-(bottom-top)*cost/maximum;y2=bottom-(bottom-top)*value/maximum
                p.setBrush(QColor('#8BE4C1' if value>=cost else pal['negative']))
                p.drawRect(QRectF(center-width/2,min(y1,y2),width,abs(y1-y2)))
            p.setPen(QColor(pal['muted']));caption=r['month'][5:]+'/'+r['month'][2:4]
            p.drawText(QRectF(center-span/2,bottom+6,span,24),Qt.AlignmentFlag.AlignCenter,caption)
            if span>=120:
                p.drawText(QRectF(center-span/2,0,span,22),Qt.AlignmentFlag.AlignCenter,brl(value) if value is not None else 'Sem referência')


class DonutChart(QWidget):
    def __init__(self):super().__init__();self.values=[];self.setMinimumHeight(300)
    def set_values(self,values):self.values=values;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);pal=colors();total=sum(value for _,value,_ in self.values)
        if active() or not total:
            p.setPen(QColor(pal['muted']));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Valores ocultos' if active() else 'Cadastre valores de referência para ver a distribuição.');return
        side=min(self.height()-16,self.width()*.5,280);rect=QRectF(6,(self.height()-side)/2,side,side);angle=90*16
        percentages=split_cents(10000,[value for _,value,_ in self.values])
        left=side+24;available=max(20,self.width()-left-8);fontmetrics=QFontMetrics(p.font())
        for i,((name,value,color),bps) in enumerate(zip(self.values,percentages)):
            extent=round(value/total*360*16);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(color));p.drawPie(rect,angle,-extent);angle-=extent
            y=(self.height()-len(self.values)*33)/2+i*33
            p.drawRoundedRect(QRectF(left,y+5,12,12),2,2);p.setPen(QColor(pal['text']))
            percent=f'{bps//100},{bps%100:02d}%';percentwidth=fontmetrics.horizontalAdvance(percent)
            text=fontmetrics.elidedText(name,Qt.TextElideMode.ElideRight,max(12,int(available-percentwidth-28)))
            p.drawText(QRectF(left+21,y,available-percentwidth-26,25),Qt.AlignmentFlag.AlignVCenter,text)
            p.drawText(QRectF(left,y,available,25),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,percent)
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(pal['surface']));p.drawEllipse(rect.adjusted(side*.25,side*.25,-side*.25,-side*.25))
        p.setPen(QColor(pal['text']));p.drawText(rect.adjusted(side*.17,side*.25,-side*.17,-side*.25),Qt.AlignmentFlag.AlignCenter,brl(total))


class PortfolioCharts(QWidget):
    def __init__(self,db):
        super().__init__();self.history=PortfolioHistory(db);self.portfolio=None;self.wide=None
        self.grid=QGridLayout(self);self.grid.setContentsMargins(0,0,0,0);self.grid.setSpacing(14)
        self.wealth_card,body=card('Evolução do patrimônio')
        filters=QHBoxLayout();self.period=ReadableComboBox()
        for count in (3,6,12,24):self.period.addItem('Últimos '+str(count)+' meses',count)
        self.period.setCurrentIndex(2);self.kind=ReadableComboBox();self.kind.addItem('Todos os tipos',None)
        self.donut_kind=ReadableComboBox();self.donut_kind.addItem('Todos os tipos',None)
        for key,title in CLASSES.items():self.kind.addItem(title,key);self.donut_kind.addItem(title,key)
        filters.addWidget(self.period);filters.addWidget(self.kind);body.addLayout(filters)
        legend=QHBoxLayout()
        for text,color in (('● Valor aplicado','#1FA77D'),('● Ganho de capital','#70CBA7'),('● Perda','#DB6A7D')):
            item=label(text,'subtitle');item.setStyleSheet('color: '+color+';');legend.addWidget(item)
        legend.addStretch();body.addLayout(legend)
        self.wealth=WealthChart();body.addWidget(self.wealth)
        note=label('Fotografias de referência registradas no Horizonte. Meses sem registros não são estimados. Custos/valores ausentes deixam o total incompleto.','subtitle');note.setWordWrap(True);body.addWidget(note)
        self.donut_card,body=card('Ativos na carteira');body.addWidget(self.donut_kind)
        self.donut=DonutChart();body.addWidget(self.donut)
        self.donut_note=label('','subtitle');self.donut_note.setWordWrap(True);body.addWidget(self.donut_note)
        for control in (self.period,self.kind,self.donut_kind):control.currentIndexChanged.connect(self.render)
        self.arrange(False)

    def arrange(self,wide):
        if wide==self.wide:return
        for widget in (self.wealth_card,self.donut_card):self.grid.removeWidget(widget)
        self.grid.addWidget(self.wealth_card,0,0);self.grid.addWidget(self.donut_card,0 if wide else 1,1 if wide else 0)
        self.grid.setColumnStretch(0,3 if wide else 1);self.grid.setColumnStretch(1,2 if wide else 0);self.wide=wide

    def resizeEvent(self,event):super().resizeEvent(event);self.arrange(self.width()>=1200)

    def refresh(self,portfolio):
        self.portfolio=portfolio;self.history.capture(portfolio);self.render()

    def render(self,*_):
        if self.portfolio is None:return
        self.wealth.set_rows(self.history.months(self.period.currentData(),self.kind.currentData()))
        category=self.donut_kind.currentData()
        if category:
            palette=list(CLASS_COLORS.values())
            values=[(r['symbol'],r['value'] or 0,palette[i%len(palette)]) for i,r in enumerate(self.portfolio['rows']) if r['asset_class']==category and r['value']]
        else:values=[(CLASSES[k],v,CLASS_COLORS[k]) for k,v in self.portfolio['classes'].items() if v]
        self.donut.set_values(values)
        self.donut_note.setText('Distribuição dos valores conhecidos; há posições sem cotação/saldo.' if not self.portfolio['complete'] else 'Valores de referência atuais. Filtre uma classe para ver seus ativos.')
