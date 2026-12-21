"""Relatório discriminado da mesma fotografia exibida na tela de quinzenas."""
import csv
import os
from datetime import datetime
from pathlib import Path
from html import escape
from horizonte.exporting import destination,csv_text,display_date
from horizonte.money import brl,number


def export_csv(report,path):
    with destination(path,'.csv') as temporary:
        with temporary.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream,delimiter=';')
            writer.writerow(['Seção','Quinzena','Vencimento','Descrição','Tipo','Categoria','Conta','Situação','Valor (R$)','Pendente (R$)','Pagamento/recebimento','Observações'])
            money=lambda value:number(value).replace('.','')
            writer.writerow(['Informação','','',csv_text(report.account_name),'','','','','','','','Fotografia gerada em '+report.generated_at])
            writer.writerow(['Modo','','',report.scope,'','','','','','','',report.explanation])
            for group,rows in [('Anterior à seleção',report.carried if report.cumulative else ()),('Lançamento',report.rows)]:
                for r in rows:
                    period='Anterior' if group!='Lançamento' else str(1 if int(r['due_date'][-2:])<=15 else 2)
                    writer.writerow([group,period,display_date(r['due_date']),csv_text(r['description']),'Receita' if r['kind']=='income' else 'Despesa',csv_text(r['category_name']),csv_text(r['account_name']),('Recebido' if r['kind']=='income' else 'Pago') if r['status']=='paid' else 'Pendente',money(r['amount_cents']),money(r['amount_cents'] if r['status']=='pending' else 0),display_date(r['paid_date']),csv_text(r['notes'])])
            def total(group,period,title,value):
                writer.writerow([group,period,'',title,'','','','',money(value),'','',''])
            for s in report.sections:
                for title,value in section_calculation(s,cumulative=report.cumulative):total('Resumo da quinzena',s.number,title,value)
            selection=[('Receitas cadastradas na seleção','income_total'),('Despesas cadastradas na seleção','expense_total'),('Ainda a receber na seleção','income_pending'),('Ainda a pagar na seleção','expense_pending')]
            if report.cumulative:selection.extend([('Receitas pendentes anteriores à seleção','carried_income'),('Contas pendentes anteriores à seleção','carried_expense'),('Total a receber até o fim, com anteriores','receivable_until_end'),('Total a pagar até o fim, com anteriores','payable_until_end')])
            for title,key in selection:total('Total da seleção','',title,report.totals[key])
            total('Total da seleção','',report.pending_result_label,report.pending_result)
            total('Total da seleção','',report.result_label,report.result)
            writer.writerow(['Nota','','',report.explanation+' Cada lançamento aparece uma vez nas linhas de detalhe. Exportação não substitui backup.'])
            stream.flush();os.fsync(stream.fileno())


def section_calculation(s,*,cumulative=False):
    t=s.totals
    result=[('Receitas cadastradas na quinzena',t['income_total']),('Despesas cadastradas na quinzena',t['expense_total']),
        ('Já recebido na quinzena',t['income_paid']),('Já pago na quinzena',t['expense_paid']),
        ('Ainda a receber na quinzena',t['income_pending']),('Ainda a pagar na quinzena',t['expense_pending']),
        ('Saldo das pendências da quinzena',t['income_pending']-t['expense_pending']),
        ('Resultado completo da quinzena',t['remaining'])]
    if cumulative:result.extend([('Saldo realizado até o fim da quinzena',s.balance),('Receitas pendentes anteriores',s.carried_income),
        ('Contas pendentes anteriores',s.carried_expense),('Saldo acumulado até o fim da quinzena',s.projected)])
    return result


def export_pdf(report,path):
    from reportlab import __file__ as reportlab_file
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,LongTable,Table,TableStyle,PageBreak,KeepTogether
    from reportlab.platypus.doctemplate import LayoutError
    if 'Horizonte' not in pdfmetrics.getRegisteredFontNames():
        fonts=Path(reportlab_file).parent/'fonts'
        pdfmetrics.registerFont(TTFont('Horizonte',str(fonts/'Vera.ttf')))
        pdfmetrics.registerFont(TTFont('HorizonteBold',str(fonts/'VeraBd.ttf')))
        pdfmetrics.registerFontFamily('Horizonte',normal='Horizonte',bold='HorizonteBold',italic='Horizonte',boldItalic='HorizonteBold')
    width=landscape(A4)[0]-72
    blue=colors.HexColor('#2563eb');ink=colors.HexColor('#20334f')
    body=ParagraphStyle('fortnight-body',fontName='Horizonte',fontSize=8.5,leading=12,textColor=ink,spaceAfter=7)
    cell=ParagraphStyle('fortnight-cell',parent=body,fontSize=8,leading=11,spaceAfter=0,splitLongWords=1)
    money=ParagraphStyle('fortnight-money',parent=cell,alignment=TA_RIGHT)
    title=ParagraphStyle('fortnight-title',parent=body,fontName='HorizonteBold',fontSize=18,leading=23,textColor=blue,spaceAfter=10)
    heading=ParagraphStyle('fortnight-heading',parent=body,fontName='HorizonteBold',fontSize=12,leading=16,spaceBefore=10,spaceAfter=8,keepWithNext=True)
    subheading=ParagraphStyle('fortnight-subheading',parent=heading,fontSize=10,leading=14)
    result_style=ParagraphStyle('fortnight-result',parent=heading,spaceBefore=5,spaceAfter=5,keepWithNext=False)
    def text(value,style=cell):return Paragraph(escape(str(value)).replace('\n','<br/>'),style)
    table_style=TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8efff')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f6f8fc')]),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,0),.5,colors.HexColor('#c8d7ed')),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)])
    def detail(rows):
        values=[['Vencimento','Realizado em','Descrição','Categoria','Conta','Tipo','Situação','Valor','Pendente']]
        for r in rows:values.append([display_date(r['due_date']),display_date(r['paid_date']),r['description'],r['category_name'],r['account_name'],'Receita' if r['kind']=='income' else 'Despesa',('Recebido' if r['kind']=='income' else 'Pago') if r['status']=='paid' else 'Pendente',brl(r['amount_cents']),brl(r['amount_cents'] if r['status']=='pending' else 0)])
        if not rows:values.append(['Sem lançamentos neste período.']+['']*8)
        result=LongTable([[text(v,money if i>=7 else cell) for i,v in enumerate(row)] for row in values],colWidths=[width*v for v in (.09,.09,.22,.09,.105,.07,.085,.125,.125)],repeatRows=1,hAlign='LEFT')
        result.setStyle(table_style);return result
    t=report.totals;end=report.sections[-1].end
    scope=report.scope
    story=[text('HORIZONTE | Planejamento por quinzena',title),text(report.reference[5:7]+'/'+report.reference[:4]+' | '+scope+' | '+report.account_name,body)]
    interval='até '+display_date(end)+', com anteriores' if report.cumulative else f'na {report.selected}ª quinzena'
    shown=report.result if report.cumulative else report.pending_result
    shown_label=report.result_label if report.cumulative else report.pending_result_label
    overview=[['Ainda a receber '+interval,'Ainda a pagar '+interval,shown_label],[brl(report.receivable),brl(report.payable),brl(abs(shown))]]
    summary=Table([[text(v) for v in row] for row in overview],colWidths=[width/3]*3);summary.setStyle(table_style)
    story.extend([summary,Spacer(1,8),text(report.explanation.replace('−','-'),body)])
    for index,s in enumerate(report.sections):
        if index:story.append(PageBreak())
        story.append(text(f'{s.number}ª quinzena | '+display_date(s.start)+' a '+display_date(s.end),heading))
        v=s.totals
        overview=[['','Receitas','Despesas'],['Cadastrado na quinzena',brl(v['income_total']),brl(v['expense_total'])],['Já realizado',brl(v['income_paid']),brl(v['expense_paid'])],['Ainda pendente',brl(v['income_pending']),brl(v['expense_pending'])]]
        subtotal=Table([[text(value,money if c else cell) for c,value in enumerate(row)] for row in overview],colWidths=[width*.44,width*.28,width*.28]);subtotal.setStyle(table_style)
        story.extend([subtotal,text('Receitas e despesas discriminadas por vencimento',subheading),detail(s.rows)])
        if report.cumulative and s.carried:
            story.append(text('Pendências anteriores consideradas nesta quinzena',subheading))
            if report.selected==0 and index:
                story.append(text('Já discriminadas na primeira quinzena deste relatório: a receber '+brl(s.carried_income)+' e a pagar '+brl(s.carried_expense)+'. Continuam incluídas no cálculo acumulado, uma única vez.',body))
            else:
                story.extend([text('Estas pendências estão fora do intervalo da quinzena e entram no cálculo acumulado.',body),detail(s.carried)])
        calculation=f"Receitas desta quinzena {brl(v['income_total'])} − despesas desta quinzena {brl(v['expense_total'])} = {brl(v['remaining'])}. Inclui os valores já recebidos e pagos. Não carrega valores da outra quinzena nem saldo anterior."
        # Fonte Vera não inclui todos os sinais matemáticos; usa hífen simples no arquivo.
        pending=v['income_pending']-v['expense_pending']
        pending_calculation=f"Ainda a receber {brl(v['income_pending'])} - ainda a pagar {brl(v['expense_pending'])} = {brl(pending)}. Considera somente valores ainda pendentes."
        story.append(KeepTogether([text('Cálculo da sobra ou falta após as pendências',subheading),text(pending_calculation,body),text(('Falta nas pendências: ' if pending<0 else 'Sobra após as pendências: ')+brl(abs(pending)),result_style)]))
        story.append(KeepTogether([text(f'Resultado completo da {s.number}ª quinzena',subheading),text(calculation.replace('−','-'),body),text('Resultado completo: '+brl(v['remaining']),result_style)]))
        if report.cumulative:
            calculation=f"Saldo realizado até {display_date(s.end)}: {brl(s.balance)} + receitas pendentes anteriores {brl(s.carried_income)} - contas pendentes anteriores {brl(s.carried_expense)} + a receber na quinzena {brl(v['income_pending'])} - a pagar na quinzena {brl(v['expense_pending'])}."
            story.append(KeepTogether([text('Cálculo do saldo acumulado',subheading),text(calculation,body),text(('Falta acumulada até ' if s.projected<0 else 'Saldo acumulado até ')+display_date(s.end)+': '+brl(abs(s.projected)),result_style)]))
    story.extend([Spacer(1,8),text('Quinzenas agrupadas pelo vencimento. Transferências não são receitas nem despesas da quinzena; no total acumulado, entram no saldo realizado. Gastos não cadastrados não entram nos cálculos. Observações completas constam no CSV. Este relatório não substitui um backup.',body)])
    def footer(canvas,doc):
        canvas.setFont('Horizonte',8);canvas.setFillColor(colors.HexColor('#526681'))
        canvas.drawString(36,20,'Gerado em '+datetime.fromisoformat(report.generated_at).strftime('%d/%m/%Y %H:%M')+' | Conta: '+report.account_name[:55])
        canvas.drawRightString(landscape(A4)[0]-36,20,'Página '+str(doc.page))
    with destination(path,'.pdf') as temporary:
        doc=SimpleDocTemplate(str(temporary),pagesize=landscape(A4),leftMargin=36,rightMargin=36,topMargin=28,bottomMargin=32,title='Planejamento por quinzena - Horizonte',author='Horizonte')
        try:doc.build(story,onFirstPage=footer,onLaterPages=footer)
        except LayoutError:raise ValueError('Não foi possível paginar o relatório. Confira os campos dos lançamentos e tente novamente.') from None
