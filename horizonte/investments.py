"""Aritmética da carteira e do aporte: inteiros, centavos e metas explícitas."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re
from horizonte.money import MAX_CENTS,number

SCALE=100_000_000
MAX_UNITS=9_000_000_000_000_000_000
CLASSES={'acoes':'Ações','fiis':'FIIs','renda_fixa':'Renda fixa','exterior':'Exterior','etfs':'ETFs','cripto':'Criptomoedas'}
CLASS_COLORS={'acoes':'#3976E8','fiis':'#8B68D9','renda_fixa':'#18A780','exterior':'#EBA540','etfs':'#36A9BA','cripto':'#DC718C'}


def units(text):
    if not isinstance(text,str) or len(text)>80:raise ValueError('Informe quantidade/preço com vírgula decimal.')
    text=text.strip().removeprefix('R$').strip()
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,8})?',text):
        raise ValueError('Use um número como 8,5083, com até oito casas decimais.')
    amount=Decimal(text.replace('.','').replace(',','.'))
    if amount>Decimal(MAX_UNITS)/SCALE:raise ValueError('Quantidade ou preço fora do limite.')
    result=int(amount*SCALE)
    if not 0<=result<=MAX_UNITS:raise ValueError('Quantidade ou preço fora do limite.')
    return result


def decimal_units(value):
    """Números de JSON/API usam ponto; nunca passam pelo parser de interface pt-BR."""
    try:amount=Decimal(str(value))
    except (InvalidOperation,ValueError,TypeError):raise ValueError('Número inválido na importação/cotação.') from None
    if not amount.is_finite() or amount<0 or amount.as_tuple().exponent < -8 or amount>Decimal(MAX_UNITS)/SCALE:
        raise ValueError('Número inválido ou com precisão excessiva.')
    return int(amount*SCALE)


def units_number(value,minimum=0):
    whole,part=divmod(value,SCALE)
    fractional=f'{part:08d}'.rstrip('0')
    fractional=fractional.ljust(minimum,'0')
    return f'{whole:,}'.replace(',','.')+(','+fractional if fractional else '')


def valuation(quantity,price):
    result=(quantity*price*100+SCALE*SCALE//2)//(SCALE*SCALE)
    if result>MAX_CENTS:raise ValueError('O valor da posição ultrapassa o limite monetário.')
    return result


def split_cents(total,weights):
    """Maiores restos, com desempate estável; soma exata ao orçamento."""
    if type(total) is not int or not 0<=total<=MAX_CENTS:raise ValueError('Aporte fora do limite.')
    values=[Fraction(w) for w in weights]
    if any(v<0 for v in values):raise ValueError('Pesos não podem ser negativos.')
    denominator=sum(values)
    if not denominator:
        if total:raise ValueError('Defina ao menos uma meta positiva.')
        return [0]*len(values)
    exact=[total*w/denominator for w in values]
    parts=[int(v) for v in exact]
    order=sorted(range(len(parts)),key=lambda i:(-(exact[i]-parts[i]),i))
    for i in order[:total-sum(parts)]:parts[i]+=1
    return parts


def toward_targets(values,weights,aporte):
    if any(type(v) is not int or v<0 for v in values) or len(values)!=len(weights):
        raise ValueError('Carteira inválida para simulação.')
    if not sum(weights):raise ValueError('Defina os percentuais desejados.')
    final=sum(values)+aporte
    gaps=[max(Fraction(0),Fraction(final*w,sum(weights))-value) for value,w in zip(values,weights)]
    return split_cents(aporte,gaps if sum(gaps) else weights)


def purchase_estimate(amount,position):
    if position['asset_class']=='renda_fixa':return dict(quantity=None,used=amount,residual=0)
    price=position['price_units']
    if not price:return dict(quantity=None,used=None,residual=amount)
    if position['asset_class'] in ('acoes','fiis','etfs'):
        quantity=(amount*SCALE//(price*100))*SCALE
    else:quantity=amount*SCALE*SCALE//(price*100)
    used=valuation(quantity,price)
    return dict(quantity=quantity,used=used,residual=amount-used)
