"""Verifica o redesenho Windows em bases fictícias e tamanhos reais de janela."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtCore import QPoint
from PySide6.QtGui import QFont,QFontDatabase,QFontMetrics
from horizonte.db import Database
from horizonte.demo import seed,seed_challenges,seed_recurring,seed_investments
from horizonte.services.finance import FinanceService
from horizonte.services.backup import BackupService
from horizonte.ui.window import MainWindow
from horizonte.ui.theme import apply_theme


def main():
    app=QApplication([])
    for name in ('segoeui.ttf','segoeuib.ttf','seguisym.ttf'):
        font=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name
        if font.exists():QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont('Segoe UI',10))
    output=ROOT/'docs/previews/v1.11.1';output.mkdir(parents=True,exist_ok=True)
    for theme in ('light','dark'):
        db=Database(ROOT/'.qa/design-release-1.11.1'/theme/'horizonte.sqlite3')
        seed(db);seed_challenges(db);seed_recurring(db);seed_investments(db);db.set_setting('theme',theme)
        from datetime import date
        from horizonte.services.investments import InvestmentService
        from horizonte.services.portfolio_history import PortfolioHistory
        from horizonte.services.recurrences import month_add
        portfolio=InvestmentService(db).portfolio()
        for offset,factor in ((-2,35),(-1,70)):
            fixture={**portfolio,'rows':[{**r,'value':r['value']*factor//100 if r['value'] is not None else None,'cost':r['cost']*factor//100 if r['cost'] is not None else None} for r in portfolio['rows']]}
            PortfolioHistory(db).capture(fixture,month_add(date.today().replace(day=1).isoformat(),offset))
        window=MainWindow(FinanceService(db),BackupService(db),demo=True)
        try:
            for width,height in ((1440,940),(1366,768),(1060,680),(900,560),(900,420),(1920,1080),(2560,1440),(3440,1440)):
                window.resize(width,height);window.show();app.processEvents();app.processEvents()
                assert window.width()==width and window.height()==height,('janela',theme,width,window.size())
                assert abs(window.title.mapTo(window,QPoint()).x()-window.sidebar.width()-28)<=4,('conteúdo afastado do menu',theme,width)
                for index in range(len(window.pages)):
                    window.navigate(index);app.processEvents();app.processEvents()
                    scroll=window.stack.currentWidget()
                    if scroll.horizontalScrollBar().maximum():
                        window.grab().save(str(output/f'falha-{theme}-{width}-{index}.png'))
                    assert scroll.horizontalScrollBar().maximum()==0,('rolagem horizontal',theme,width,index)
                    if index==9:
                        investments=window.pages[9]
                        for tab in range(4):
                            investments.tabs.setCurrentIndex(tab)
                            if tab==1:investments.amount.setText('1.000,00');investments.simulate()
                            app.processEvents();app.processEvents()
                            if scroll.horizontalScrollBar().maximum():window.grab().save(str(output/f'falha-investimentos-{theme}-{width}-{tab}.png'))
                            assert scroll.horizontalScrollBar().maximum()==0,('investimentos',theme,width,tab)
                            if width in (1440,1920,3440):window.grab().save(str(output/f'{theme}-{width}-investimentos-{tab}.png'))
                        investments.tabs.setCurrentIndex(0);app.processEvents()
                    if index==0:
                        for key in ('income','expense','balance','projected'):
                            value=window.pages[0].planning.metrics[key].value
                            assert QFontMetrics(value.font()).horizontalAdvance(value.text())<=value.contentsRect().width(),('valor cortado',theme,width,key)
                        planning=window.pages[0].planning
                        for control in (planning.more_options,planning.help_button,window.pages[0].details_toggle):
                            control.click();app.processEvents();app.processEvents()
                            if scroll.horizontalScrollBar().maximum():
                                window.grab().save(str(output/f'falha-expandido-{theme}-{width}.png'))
                            assert scroll.horizontalScrollBar().maximum()==0,('painel expandido',theme,width,control.text())
                            if control is window.pages[0].details_toggle and width>=1920:
                                window.grab().save(str(output/f'{theme}-{width}-analises.png'))
                                page=window.pages[0]
                                if width>=2560:
                                    assert page.analysis_column.x()>page.planning.x()+page.planning.width(),('análises sem coluna lateral',width)
                                else:
                                    assert page.analysis_column.y()>=page.planning.y()+page.planning.height(),('análises sobrepostas',width)
                            control.click();app.processEvents();app.processEvents()
                    if width in (1440,1920,3440) or width==1366 and index==0:
                        window.grab().save(str(output/f'{theme}-{width}-{index}.png'))
            window.resize(1440,940);window.navigate(0);app.processEvents();app.processEvents()
            window.toggle_privacy();app.processEvents();app.processEvents()
            window.grab().save(str(output/f'{theme}-privado.png'))
            assert all(p.value()==0 for p in window.pages[0].planning.commitment_bars)
            window.toggle_privacy()
            window.toggle_theme();app.processEvents();window.toggle_theme();app.processEvents()
        finally:window.close();db.close()
        print(theme+': dez telas em oito tamanhos; quatro abas de investimentos, análises abertas e modo privado.',flush=True)
    db=Database(ROOT/'.qa/design-release-1.11.1/empty/horizonte.sqlite3')
    window=MainWindow(FinanceService(db),BackupService(db),demo=True)
    try:
        window.resize(1366,768);window.show();app.processEvents();app.processEvents()
        window.grab().save(str(output/'sem-dados.png'))
        assert not window.service.accounts()
        assert window.stack.currentWidget().horizontalScrollBar().maximum()==0
    finally:window.close();db.close()
    print('Base vazia: aprovada. Capturas em '+str(output))


if __name__=='__main__':main()
