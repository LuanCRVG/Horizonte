"""Compras e vendas registradas: custo ponderado, sem cálculo de impostos."""
from datetime import date
from fractions import Fraction
from horizonte.investments import SCALE,MAX_UNITS,valuation
from horizonte.money import MAX_CENTS


def rounded(value):
    value=Fraction(value)
    if value<0:return -rounded(-value)
    return (value.numerator*2+value.denominator)//(2*value.denominator)


def valid_trade(values):
    operation=values.get('operation');day=values.get('traded_on')
    if operation not in ('buy','sell'):raise ValueError('Escolha Compra ou Venda.')
    try:
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day:raise ValueError()
    except (ValueError,TypeError):raise ValueError('Informe uma data válida para a operação.') from None
    result=dict(operation=operation,traded_on=day)
    for key in ('quantity_units','price_units'):
        value=values.get(key)
        if type(value) is not int or not 1<=value<=MAX_UNITS:raise ValueError('Quantidade e preço devem ser positivos.')
        result[key]=value
    fees=values.get('fees_cents',0);notes=values.get('notes','')
    if type(fees) is not int or not 0<=fees<=MAX_CENTS:raise ValueError('Confira os outros custos da operação.')
    if not isinstance(notes,str) or len(notes)>2000:raise ValueError('Use até 2.000 caracteres nas observações.')
    result.update(fees_cents=fees,notes=notes.strip())
    gross=valuation(result['quantity_units'],result['price_units'])
    if gross<=0 or gross+fees>MAX_CENTS:raise ValueError('O valor da operação deve ser positivo e estar dentro do limite monetário.')
    if operation=='sell' and fees>gross:raise ValueError('Os custos da venda não podem superar o valor vendido.')
    return result


def replay(opening_quantity,opening_average,trades,asset_class):
    """A posição inicial precede o histórico; operações do mesmo dia seguem o cadastro."""
    quantity=opening_quantity
    cost=Fraction(quantity*opening_average*100,SCALE*SCALE)
    if quantity and not opening_average:raise ValueError('Informe o preço médio da posição inicial antes de registrar operações.')
    history=[]
    for record in sorted(trades,key=lambda r:(r['traded_on'],r['id'])):
        r=valid_trade(record);amount=r['quantity_units'];gross=valuation(amount,r['price_units'])
        if asset_class=='renda_fixa':raise ValueError('Renda fixa usa saldo e valor aplicado informados. Compras/vendas são para ativos com quantidade e preço.')
        if asset_class in ('acoes','fiis','etfs') and amount%SCALE:raise ValueError('Ações, FIIs e ETFs devem ter quantidade inteira de unidades.')
        realized=None
        if r['operation']=='buy':quantity+=amount;cost+=gross+r['fees_cents']
        else:
            if amount>quantity:raise ValueError('A venda supera a quantidade disponível nessa data. Confira a posição inicial e os lançamentos anteriores.')
            removed=cost*amount/quantity
            cost-=removed;quantity-=amount
            realized=rounded(Fraction(gross-r['fees_cents'])-removed)
        if quantity>MAX_UNITS or cost>MAX_CENTS:raise ValueError('A posição ultrapassa o limite permitido.')
        average=rounded(cost*SCALE*SCALE/(quantity*100)) if quantity else 0
        if average>MAX_UNITS:raise ValueError('O preço médio ultrapassa o limite permitido.')
        history.append({**record,'gross_cents':gross,'total_cents':gross+r['fees_cents'] if r['operation']=='buy' else gross-r['fees_cents'],
                        'realized_cents':realized,'quantity_after':quantity,'average_after':average,'cost_after':rounded(cost)})
    return dict(quantity_units=quantity,average_units=rounded(cost*SCALE*SCALE/(quantity*100)) if quantity else 0,
                cost_cents=rounded(cost),realized_cents=sum(r['realized_cents'] or 0 for r in history),history=history)
