"""Exportação atômica da fotografia exibida no relatório. Não lê o banco."""
from contextlib import contextmanager
from datetime import date,datetime
from html import escape
from pathlib import Path
import csv
import os
import uuid

from horizonte.money import brl,number


def display_date(value):
    return date.fromisoformat(value).strftime('%d/%m/%Y') if value else '-'


@contextmanager
def destination(path,suffix):
    path=Path(path)
    if path.suffix.lower()!=suffix:
        raise ValueError('Use a extensão '+suffix+' para esta exportação.')
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.partial')
    try:
        yield temporary
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def csv_text(text):
    text=str(text)
    # Campos textuais não são fórmulas quando abertos no Excel.
    return "'"+text if text.lstrip().startswith(('=','+','-','@','\t','\r')) else text


def export_csv(report,path):
    with destination(path,'.csv') as temporary:
        with temporary.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream,delimiter=';')
            writer.writerow(['Data do filtro','Descrição','Tipo','Categoria','Conta','Vencimento','Pagamento/recebimento','Situação','Previsto (R$)','Realizado (R$)','Pendente (R$)','Observações','Recorrência','Comprovantes (imagens)'])
            for r in report.rows:
                effective=r['due_date'] if report.filters.basis=='due' else r['paid_date'] or r['due_date']
                monetary=lambda value:number(value).replace('.','')
                writer.writerow([display_date(effective),csv_text(r['description']),'Receita' if r['kind']=='income' else 'Despesa',csv_text(r['category_name']),csv_text(r['account_name']),display_date(r['due_date']),display_date(r['paid_date']),'Realizado' if r['status']=='paid' else 'Pendente',monetary(r['amount_cents']),monetary(r['amount_cents'] if r['status']=='paid' else 0),monetary(r['amount_cents'] if r['status']=='pending' else 0),csv_text(r['notes']),'Mensal' if r['series_id'] else 'Avulso',len(r.get('receipts',()))])
            stream.flush()
            os.fsync(stream.fileno())


def export_pdf(report,path,*,receipts=()):
    from reportlab import __file__ as reportlab_file
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,LongTable,Table,TableStyle,KeepTogether,PageBreak,Image
    from reportlab.graphics.shapes import Drawing,Rect,String,Line,PolyLine
    fonts=Path(reportlab_file).parent/'fonts'
    if 'Horizonte' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('Horizonte',str(fonts/'Vera.ttf')))
        pdfmetrics.registerFont(TTFont('HorizonteBold',str(fonts/'VeraBd.ttf')))
        pdfmetrics.registerFontFamily('Horizonte',normal='Horizonte',bold='HorizonteBold',italic='Horizonte',boldItalic='HorizonteBold')
    blue=colors.HexColor('#2563eb')
    ink=colors.HexColor('#20334f')
    body=ParagraphStyle('body',fontName='Horizonte',fontSize=8.5,leading=12,textColor=ink,spaceAfter=7,splitLongWords=1)
    cell=ParagraphStyle('cell',parent=body,fontSize=8,leading=11,spaceAfter=0)
    money=ParagraphStyle('money',parent=cell,alignment=TA_RIGHT)
    heading=ParagraphStyle('heading',parent=body,fontName='HorizonteBold',fontSize=17,leading=22,textColor=blue,spaceAfter=12)
    section=ParagraphStyle('section',parent=body,fontName='HorizonteBold',fontSize=11,leading=15,spaceBefore=12,spaceAfter=8)
    def text(value,style=cell):
        return Paragraph(escape(str(value)).replace('\n','<br/>'),style)
    payments=report.filters.kind=='expense' and report.filters.status=='paid'
    story=[text('HORIZONTE | Pagamentos e comprovantes' if payments else 'HORIZONTE | Relatório financeiro',heading),
        text(display_date(report.filters.start)+' a '+display_date(report.filters.end)+' | '+str(len(report.rows))+' lançamento(s)',body),
        text(report.description,body)]
    totals=report.totals
    summary=[['','Receitas','Despesas','Resultado'],
        ['Realizado',brl(totals['income_paid']),brl(totals['expense_paid']),brl(totals['result'])],
        ['Pendente',brl(totals['income_pending']),brl(totals['expense_pending']),brl(totals['income_pending']-totals['expense_pending'])],
        ['Previsto total',brl(totals['income_paid']+totals['income_pending']),brl(totals['expense_paid']+totals['expense_pending']),brl(totals['planned_result'])]]
    if payments:summary=[['Títulos pagos','Total pago','Fotos de comprovantes'],[len(report.rows),brl(totals['expense_paid']),sum(len(r.get('receipts',())) for r in report.rows)]]
    summary_table=Table([[text(v,money if c else cell) for c,v in enumerate(row)] for row in summary],colWidths=[230,230,230] if payments else [150,180,180,180])
    summary_table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8efff')),('BACKGROUND',(0,1),(-1,-1),colors.HexColor('#f6f8fc')),('BOX',(0,0),(-1,-1),.4,colors.HexColor('#dce5f0')),('BOTTOMPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),8)]))
    explanation=('Somente contas pagas dos filtros selecionados. Cada pagamento entra uma única vez no total, mesmo com várias fotos. As imagens, quando incluídas, aparecem nas páginas seguintes. Este relatório não substitui um backup completo.' if payments else 'Previsto total = realizado + pendente. Transferências entre contas próprias não entram nos totais. Este relatório não substitui um backup completo.')
    story.extend([Spacer(1,5),summary_table,Spacer(1,8),text(explanation,body),text('Títulos pagos discriminados' if payments else 'Lançamentos filtrados',section)])
    headers=['Pagamento','Descrição / identificação','Categoria','Conta','Valor pago','Fotos'] if payments else ['Data¹','Descrição','Categoria','Conta','Tipo','Situação','Previsto','Realizado','Pendente']
    data=[[text(h) for h in headers]]
    for r in report.rows:
        effective=r['due_date'] if report.filters.basis=='due' else r['paid_date'] or r['due_date']
        values=[display_date(effective),r['description'],r['category_name'],r['account_name'],'Receita' if r['kind']=='income' else 'Despesa','Realizado' if r['status']=='paid' else 'Pendente',brl(r['amount_cents']),brl(r['amount_cents'] if r['status']=='paid' else 0),brl(r['amount_cents'] if r['status']=='pending' else 0)]
        if payments:values=[display_date(r['paid_date']),f"#{r['id']} · {r['description']}",r['category_name'],r['account_name'],brl(r['amount_cents']),len(r.get('receipts',()))]
        data.append([text(v,money if (c>=4 if payments else c>=6) else cell) for c,v in enumerate(values)])
    if not report.rows:
        data.append([text('Nenhum lançamento para estes filtros.')]+[text('') for _ in range(len(headers)-1)])
    width=landscape(A4)[0]-72
    weights=[.11,.33,.17,.17,.15,.07] if payments else [.08,.23,.105,.105,.065,.085,.11,.11,.11]
    detail=LongTable(data,colWidths=[width*v for v in weights],repeatRows=1,hAlign='LEFT')
    detail.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8efff')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f7f9fc')]),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,0),.6,colors.HexColor('#c8d7ed')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
    story.extend([detail,Spacer(1,8),text('Cada foto é identificada pelo número # do título. Observações e datas completas constam no CSV.' if payments else '¹ Data conforme o critério indicado nos filtros. Notas e datas completas de vencimento/pagamento constam na exportação CSV.',body)])
    if not payments:
        # Desenhos vetoriais: os valores continuam inteiros; a escala só posiciona o desenho.
        chart=Drawing(width,185)
        chart.add(String(0,170,'Comparação mensal - últimos 12 meses do período filtrado',fontName='HorizonteBold',fontSize=10,fillColor=ink))
        palette=[colors.HexColor(c) for c in ('#178267','#bf485c','#78b9a6','#e9a9b3')]
        keys=['income_paid','expense_paid','income_pending','expense_pending']
        for i,label in enumerate(('Recebido','Pago','A receber','A pagar')):
            chart.add(Rect(i*110,145,8,8,fillColor=palette[i],strokeColor=None))
            chart.add(String(i*110+13,145,label,fontName='Horizonte',fontSize=8,fillColor=ink))
        highest=max([r[k] for r in report.monthly for k in keys]+[0])
        step=(width-40)/max(1,len(report.monthly))
        for i,row in enumerate(report.monthly):
            x=20+i*step
            for j,key in enumerate(keys):
                height=row[key]*105/max(1,highest)
                chart.add(Rect(x+j*step*.18,25,step*.14,height,fillColor=palette[j],strokeColor=None))
            chart.add(String(x,10,row['reference'][5:7]+'/'+row['reference'][2:4],fontName='Horizonte',fontSize=8,fillColor=ink))
        chart.add(Line(10,25,width-5,25,strokeColor=colors.HexColor('#c8d7ed')))
        chart.add(String(width,145,'Maior valor: '+brl(highest if report.monthly else 0),fontName='Horizonte',fontSize=8,textAnchor='end',fillColor=ink))
        story.extend([Spacer(1,12),KeepTogether([chart])])
        balance=Drawing(width,145)
        balance.add(String(0,130,'Saldo realizado - conta selecionada, todas as categorias/situações',fontName='HorizonteBold',fontSize=10,fillColor=ink))
        values=[v for _,v in report.balances]
        low=min(values+[0]);high=max(values+[0]);spread=max(1,high-low)
        coordinates=[]
        for i,(cutoff,value) in enumerate(report.balances):
            x=20+i*(width-40)/max(1,len(values)-1)
            y=28+(value-low)*75/spread
            coordinates.extend([x,y])
            if i==len(values)-1 or i%max(1,(len(values)+4)//5)==0:
                balance.add(String(x,10,cutoff[8:10]+'/'+cutoff[5:7],fontName='Horizonte',fontSize=8,fillColor=ink))
        if len(coordinates)>=4:
            balance.add(PolyLine(coordinates,strokeColor=blue,strokeWidth=2,fillColor=None))
        balance.add(String(width,112,'Última posição: '+brl(values[-1] if values else 0),fontName='Horizonte',fontSize=8,textAnchor='end',fillColor=ink))
        story.append(KeepTogether([balance]))
    if receipts:
        from io import BytesIO
        from horizonte.services.receipts import oriented_image
        for number,(row,receipt) in enumerate(receipts,1):
            caption=[text(f'Comprovante {number} de {len(receipts)} | Conta #{row["id"]}',heading),
                text(row['description'],section),
                text(f"Pago em {display_date(row['paid_date'])} | {brl(row['amount_cents'])} | {row['account_name']} | {row['category_name']}",body),
                text(receipt['filename'],body)]
            used=sum(part.wrap(width,10000)[1]+part.getSpaceBefore()+part.getSpaceAfter() for part in caption)
            height=max(80,landscape(A4)[1]-68-used-24)
            story.extend([PageBreak(),*caption])
            pixels=oriented_image(receipt['content']);stream=BytesIO();pixels.save(stream,format='PNG');stream.seek(0)
            scale=min(width/pixels.width,height/pixels.height,1)
            picture=Image(stream,width=pixels.width*scale,height=pixels.height*scale)
            picture.hAlign='CENTER';story.append(picture)
    def footer(canvas,doc):
        canvas.setFont('Horizonte',8)
        canvas.setFillColor(colors.HexColor('#526681'))
        canvas.drawString(36,20,'Gerado em '+datetime.fromisoformat(report.generated_at).strftime('%d/%m/%Y %H:%M')+' | Dados locais - não é backup')
        canvas.drawRightString(landscape(A4)[0]-36,20,'Página '+str(doc.page))
    with destination(path,'.pdf') as temporary:
        doc=SimpleDocTemplate(str(temporary),pagesize=landscape(A4),leftMargin=36,rightMargin=36,topMargin=32,bottomMargin=36,title='Relatório financeiro - Horizonte',author='Horizonte')
        doc.build(story,onFirstPage=footer,onLaterPages=footer)
