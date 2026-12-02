"""Ícones lineares próprios, desenhados pelo Qt, sem arquivos externos."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from horizonte.ui.theme import colors


def icon(kind='brand', size=24, *, color=None):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    p.setPen(QPen(QColor(color or colors()['accent']), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if kind == 'brand':
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#2563eb'))
        p.drawRoundedRect(QRectF(0, 0, 24, 24), 6, 6)
        p.setPen(QPen(QColor('white'), 1.6))
        p.drawArc(QRectF(6, 6, 12, 12), 0, 180 * 16)
        p.drawLine(4, 14, 20, 14)
        p.drawLine(7, 18, 17, 18)
    elif kind == 'Investimentos':
        p.drawLine(3,21,21,21);p.drawLine(3,21,3,4)
        path=QPainterPath(QPointF(5,16));path.lineTo(10,11);path.lineTo(14,14);path.lineTo(21,5);p.drawPath(path)
        p.drawLine(16,5,21,5);p.drawLine(21,5,21,10)
    elif kind == 'arrow_in':
        p.drawLine(5,19,19,5);p.drawLine(5,5,19,5);p.drawLine(19,5,19,19)
    elif kind == 'arrow_out':
        p.drawLine(5,5,19,19);p.drawLine(5,19,19,19);p.drawLine(19,5,19,19)
    elif kind == 'spark':
        path=QPainterPath(QPointF(12,2))
        for x,y in ((15,9),(22,12),(15,15),(12,22),(9,15),(2,12),(9,9),(12,2)):path.lineTo(x,y)
        p.drawPath(path)
    elif kind == 'sync':
        p.drawArc(QRectF(4,4,16,16),35*16,160*16);p.drawArc(QRectF(4,4,16,16),215*16,160*16)
        p.drawLine(20,3,20,9);p.drawLine(14,9,20,9);p.drawLine(4,15,4,21);p.drawLine(4,15,10,15)
    elif kind == 'inbox':
        path=QPainterPath(QPointF(3,14))
        for x,y in ((6,5),(18,5),(21,14),(21,20),(3,20),(3,14),(8,14),(10,17),(14,17),(16,14),(21,14)):path.lineTo(x,y)
        p.drawPath(path)
    elif kind == 'Guardar e aproveitar':
        p.drawRoundedRect(QRectF(3,7,18,14),3,3);p.drawLine(8,3,16,3);p.drawLine(12,3,12,7);p.drawEllipse(QRectF(8,10,8,8));p.drawLine(12,11,12,17)
    elif kind in ('eye','eye_off'):
        path=QPainterPath(QPointF(2,12));path.cubicTo(7,3,17,3,22,12);path.cubicTo(17,21,7,21,2,12);p.drawPath(path)
        p.drawEllipse(QRectF(9,9,6,6))
        if kind=='eye_off':p.drawLine(3,3,21,21)
    elif kind == 'moon':
        path=QPainterPath(QPointF(18,4));path.cubicTo(5,0,0,16,11,21);path.cubicTo(17,23,22,18,22,14);path.cubicTo(12,18,8,8,18,4)
        p.drawPath(path)
    elif kind == 'sun':
        p.drawEllipse(QRectF(7,7,10,10))
        for x1,y1,x2,y2 in [(12,1,12,4),(12,20,12,23),(1,12,4,12),(20,12,23,12),(4,4,6,6),(18,18,20,20),(4,20,6,18),(18,6,20,4)]:p.drawLine(x1,y1,x2,y2)
    elif kind in ('Resumo', 'home'):
        path = QPainterPath(QPointF(3, 11))
        for x, y in [(12, 3), (21, 11), (18, 11), (18, 21), (14, 21), (14, 15), (10, 15), (10, 21), (6, 21), (6, 11)]:
            path.lineTo(x, y)
        p.drawPath(path)
    elif kind == 'Contas':
        p.drawRoundedRect(QRectF(3, 5, 18, 15), 3, 3)
        p.drawLine(3, 10, 21, 10)
        p.drawLine(7, 16, 10, 16)
    elif kind == 'Transações':
        p.drawLine(3, 7, 21, 7)
        p.drawLine(17, 3, 21, 7)
        p.drawLine(17, 11, 21, 7)
        p.drawLine(3, 17, 21, 17)
        p.drawLine(3, 17, 7, 13)
        p.drawLine(3, 17, 7, 21)
    elif kind in ('Categorias', 'tag'):
        path = QPainterPath(QPointF(3, 4))
        for x, y in [(12, 4), (21, 13), (13, 21), (3, 11), (3, 4)]:
            path.lineTo(x, y)
        p.drawPath(path)
        p.drawEllipse(QPointF(7, 8), 1, 1)
    elif kind == 'Orçamentos':
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawLine(12, 3, 12, 12)
        p.drawLine(12, 12, 20, 17)
    elif kind == 'Desafios':
        p.drawRoundedRect(QRectF(7, 3, 10, 12), 3, 3)
        p.drawArc(QRectF(2, 4, 8, 8), 90 * 16, 180 * 16)
        p.drawArc(QRectF(14, 4, 8, 8), -90 * 16, 180 * 16)
        p.drawLine(12, 15, 12, 21)
        p.drawLine(8, 21, 16, 21)
    elif kind == 'pill':
        p.translate(12,12);p.rotate(40)
        p.drawRoundedRect(QRectF(-4.5,-9,9,18),4.5,4.5)
        p.drawLine(-4,0,4,0)
    elif kind == 'first_aid':
        p.drawRoundedRect(QRectF(3,7,18,14),3,3);p.drawRoundedRect(QRectF(8,3,8,4),1,1)
        p.drawLine(12,11,12,17);p.drawLine(9,14,15,14)
    elif kind == 'heart':
        path=QPainterPath(QPointF(12,21));path.cubicTo(9,18,2,13,2,8);path.cubicTo(2,1,10,1,12,7)
        path.cubicTo(14,1,22,1,22,8);path.cubicTo(22,13,15,18,12,21);p.drawPath(path)
    elif kind == 'bench_press':
        p.drawLine(2,6,22,6);p.drawRoundedRect(QRectF(3,3,3,6),1,1);p.drawRoundedRect(QRectF(18,3,3,6),1,1)
        p.drawLine(5,9,5,21);p.drawLine(19,9,19,21)
        p.drawRoundedRect(QRectF(8,14,9,3),1,1);p.drawLine(9,17,9,21);p.drawLine(16,17,16,21)
    elif kind == 'dumbbell':
        p.rotate(-25);p.translate(-5,5)
        p.drawLine(7,9,17,9);p.drawRoundedRect(QRectF(3,4,4,10),1,1);p.drawRoundedRect(QRectF(17,4,4,10),1,1)
        p.drawLine(1,7,1,11);p.drawLine(23,7,23,11)
    elif kind == 'cart':
        path=QPainterPath(QPointF(2,3));path.lineTo(5,3);path.lineTo(8,16);path.lineTo(19,16);path.lineTo(22,7);path.lineTo(6,7);p.drawPath(path)
        p.drawEllipse(QPointF(9,21),1.3,1.3);p.drawEllipse(QPointF(18,21),1.3,1.3)
    elif kind == 'utensils':
        for x in (3,6,9):p.drawLine(x,3,x,9)
        p.drawArc(QRectF(3,6,6,7),180*16,180*16);p.drawLine(6,13,6,22)
        path=QPainterPath(QPointF(20,22));path.lineTo(20,2);path.cubicTo(15,5,14,11,16,13);path.lineTo(20,13);p.drawPath(path)
    elif kind == 'coffee':
        p.drawRoundedRect(QRectF(3,8,14,12),2,2);p.drawArc(QRectF(14,9,8,8),-90*16,180*16)
        p.drawLine(2,22,20,22)
        for x in (6,10,14):p.drawLine(x,2,x,5)
    elif kind == 'car':
        path=QPainterPath(QPointF(3,12));path.lineTo(6,5);path.lineTo(18,5);path.lineTo(21,12);p.drawPath(path)
        p.drawRoundedRect(QRectF(2,11,20,8),2,2);p.drawLine(4,19,4,22);p.drawLine(20,19,20,22)
        p.drawLine(5,15,7,15);p.drawLine(17,15,19,15)
    elif kind == 'bus':
        p.drawRoundedRect(QRectF(4,2,16,18),3,3);p.drawLine(4,12,20,12);p.drawLine(12,3,12,12)
        p.drawLine(7,16,9,16);p.drawLine(15,16,17,16);p.drawLine(7,20,7,23);p.drawLine(17,20,17,23)
    elif kind == 'bike':
        p.drawEllipse(QRectF(1,12,9,9));p.drawEllipse(QRectF(15,12,9,9))
        path=QPainterPath(QPointF(5,16));path.lineTo(9,7);path.lineTo(15,16);path.lineTo(5,16);path.lineTo(16,7);path.lineTo(20,16);p.drawPath(path)
        p.drawLine(7,6,11,6);p.drawLine(15,3,18,3);p.drawLine(18,3,20,6)
    elif kind == 'plane':
        path=QPainterPath(QPointF(3,12))
        for x,y in ((10,9),(10,3),(13,2),(14,9),(21,12),(21,14),(14,13),(14,19),(17,21),(17,22),(12,21),(7,22),(7,21),(10,19),(10,13),(3,14),(3,12)):path.lineTo(x,y)
        p.drawPath(path)
    elif kind == 'book':
        path=QPainterPath(QPointF(12,5));path.cubicTo(8,2,4,3,2,4);path.lineTo(2,20);path.cubicTo(6,18,9,19,12,21)
        path.cubicTo(15,19,18,18,22,20);path.lineTo(22,4);path.cubicTo(18,2,15,3,12,5);path.lineTo(12,21);p.drawPath(path)
    elif kind == 'graduation':
        path=QPainterPath(QPointF(1,8))
        for x,y in ((12,3),(23,8),(12,13),(1,8)):path.lineTo(x,y)
        p.drawPath(path);p.drawLine(22,9,22,17)
        path=QPainterPath(QPointF(5,11));path.lineTo(5,18);path.quadTo(12,23,19,18);path.lineTo(19,11);p.drawPath(path)
    elif kind == 'gamepad':
        path=QPainterPath(QPointF(6,6));path.cubicTo(2,6,1,18,3,20);path.cubicTo(5,22,8,17,9,17);path.lineTo(15,17)
        path.cubicTo(17,17,19,22,21,20);path.cubicTo(23,18,22,6,18,6);path.closeSubpath();p.drawPath(path)
        p.drawLine(5,10,5,14);p.drawLine(3,12,7,12);p.drawEllipse(QPointF(17,10),.7,.7);p.drawEllipse(QPointF(20,13),.7,.7)
    elif kind == 'music':
        p.drawLine(9,18,9,5);p.drawLine(9,5,21,2);p.drawLine(21,2,21,15);p.drawLine(9,9,21,6)
        p.drawEllipse(QRectF(2,16,7,5));p.drawEllipse(QRectF(14,14,7,5))
    elif kind == 'shopping_bag':
        p.drawRoundedRect(QRectF(3,7,18,15),2,2);p.drawArc(QRectF(8,2,8,11),0,180*16)
        p.drawLine(8,6,8,10);p.drawLine(16,6,16,10)
    elif kind == 'shirt':
        path=QPainterPath(QPointF(8,3))
        for x,y in ((4,5),(1,10),(5,12),(7,9),(7,22),(17,22),(17,9),(19,12),(23,10),(20,5),(16,3)):path.lineTo(x,y)
        path.quadTo(12,9,8,3);p.drawPath(path)
    elif kind == 'paw':
        for x,y,rx,ry in ((4,9,2,3),(9,5,2,3),(15,5,2,3),(20,9,2,3)):p.drawEllipse(QPointF(x,y),rx,ry)
        path=QPainterPath(QPointF(5,19));path.cubicTo(5,15,9,11,12,11);path.cubicTo(15,11,19,15,19,19)
        path.cubicTo(19,23,15,21,12,21);path.cubicTo(9,21,5,23,5,19);p.drawPath(path)
    elif kind == 'baby':
        p.drawEllipse(QRectF(3,4,18,18));p.drawArc(QRectF(8,1,6,7),-90*16,230*16)
        p.drawEllipse(QPointF(8,12),.7,.7);p.drawEllipse(QPointF(16,12),.7,.7);p.drawArc(QRectF(8,13,8,6),180*16,180*16)
    elif kind == 'gift':
        p.drawRect(QRectF(3,10,18,12));p.drawRect(QRectF(2,7,20,4));p.drawLine(12,7,12,22)
        path=QPainterPath(QPointF(12,7));path.cubicTo(1,7,6,-3,12,7);path.cubicTo(23,7,18,-3,12,7);p.drawPath(path)
    elif kind == 'phone':
        p.drawRoundedRect(QRectF(6,1,12,22),3,3);p.drawLine(10,4,14,4);p.drawLine(11,20,13,20)
    elif kind == 'wifi':
        for r in (10,7,4):p.drawArc(QRectF(12-r,11-r,2*r,2*r),40*16,100*16)
        p.drawEllipse(QPointF(12,18),1,1)
    elif kind == 'bolt':
        path=QPainterPath(QPointF(14,1))
        for x,y in ((4,14),(11,14),(10,23),(21,9),(14,9),(14,1)):path.lineTo(x,y)
        p.drawPath(path)
    elif kind == 'water':
        path=QPainterPath(QPointF(12,1));path.cubicTo(10,7,3,12,3,16);path.cubicTo(3,25,21,25,21,16);path.cubicTo(21,12,14,7,12,1);p.drawPath(path)
        p.drawArc(QRectF(7,12,10,8),180*16,90*16)
    elif kind == 'tools':
        path=QPainterPath(QPointF(20,2));path.lineTo(16,6);path.lineTo(18,8);path.lineTo(22,4);path.cubicTo(25,12,17,15,14,12)
        path.lineTo(5,21);path.quadTo(1,23,2,18);path.lineTo(11,9);path.cubicTo(8,5,12,0,16,2);p.drawPath(path)
    elif kind == 'calendar':
        p.drawRoundedRect(QRectF(3,4,18,18),2,2);p.drawLine(3,10,21,10);p.drawLine(7,1,7,7);p.drawLine(17,1,17,7)
        p.drawLine(7,14,10,14);p.drawLine(14,14,17,14);p.drawLine(7,18,10,18)
    elif kind == 'wallet':
        p.drawRoundedRect(QRectF(2,5,20,16),3,3);p.drawRoundedRect(QRectF(15,10,8,6),1,1);p.drawEllipse(QPointF(18,13),.7,.7)
        p.drawLine(4,5,18,2);p.drawLine(18,2,18,5)
    elif kind == 'bank':
        path=QPainterPath(QPointF(2,8));path.lineTo(12,2);path.lineTo(22,8);path.closeSubpath();p.drawPath(path)
        for x in (5,12,19):p.drawLine(x,10,x,19)
        p.drawLine(2,21,22,21);p.drawLine(1,23,23,23)
    elif kind == 'briefcase':
        p.drawRoundedRect(QRectF(2,7,20,15),2,2);p.drawRoundedRect(QRectF(8,2,8,5),1,1)
        p.drawLine(2,13,22,13);p.drawLine(10,13,14,13);p.drawLine(12,12,12,16)
    elif kind == 'Investimentos':
        p.drawRoundedRect(QRectF(3,3,18,18),3,3)
        path=QPainterPath(QPointF(6,17));path.lineTo(10,12);path.lineTo(13,14);path.lineTo(18,7);p.drawPath(path)
        p.drawLine(14,7,18,7);p.drawLine(18,7,18,11)
    elif kind == 'Relatórios':
        for x, y in [(4, 14), (10, 9), (16, 3)]:
            p.drawRoundedRect(QRectF(x, y, 4, 21 - y), 1, 1)
    else:
        p.drawEllipse(QRectF(5, 5, 14, 14))
        p.drawEllipse(QRectF(9, 9, 6, 6))
        for a, b, c, d in [(12, 2, 12, 5), (12, 19, 12, 22), (2, 12, 5, 12), (19, 12, 22, 12), (4, 4, 6, 6), (18, 18, 20, 20), (4, 20, 6, 18), (18, 6, 20, 4)]:
            p.drawLine(a, b, c, d)
    p.end()
    return QIcon(pixmap)


def category_icon(kind='tag', color='#2563EB', size=28):
    """Cor escolhida com símbolo branco/preto de contraste, inclusive branco puro."""
    bg=QColor(color)
    channels=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in (bg.redF(),bg.greenF(),bg.blueF())]
    luminance=sum(v*w for v,w in zip(channels,(.2126,.7152,.0722)))
    foreground='#101820' if luminance>.179 else '#FFFFFF'
    pixmap=QPixmap(size,size);pixmap.fill(Qt.GlobalColor.transparent)
    p=QPainter(pixmap);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(colors()['border']),.7));p.setBrush(bg)
    p.drawRoundedRect(QRectF(.5,.5,size-1,size-1),size*.23,size*.23)
    inset=max(3,round(size*.17));inside=size-2*inset
    p.drawPixmap(inset,inset,icon(kind,inside,color=foreground).pixmap(inside,inside));p.end()
    return QIcon(pixmap)
