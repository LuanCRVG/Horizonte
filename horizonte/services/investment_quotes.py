"""Preços públicos de fechamento da brapi; não envia posições nem quantidades."""
from datetime import datetime,timezone
from decimal import Decimal
import json,re
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import URLError
from horizonte.investments import decimal_units

URL='https://brapi.dev/api/quote/list'
MAX_RESPONSE=2_000_000
SOURCE='brapi · fechamento; data do pregão não informada'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise URLError('Redirecionamento não permitido.')


def fetch_quotes(symbols,*,opener=None):
    wanted=set(symbols)
    if len(wanted)>100 or any(not isinstance(s,str) or not re.fullmatch(r'[A-Z]{4,6}\d{1,2}',s) for s in wanted):
        raise ValueError('A consulta automática aceita até 100 códigos de ativos listados na B3.')
    if not wanted:return dict(quotes=[],missing=[])
    opener=opener or build_opener(NoRedirect())
    found={};checked=datetime.now(timezone.utc).isoformat(timespec='seconds')
    for page in range(1,6):
        request=Request(URL+f'?limit=2000&page={page}',headers={'User-Agent':'Horizonte/1.9','Accept':'application/json'})
        try:
            with opener.open(request,timeout=10) as response:
                raw=response.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE:raise ValueError('A resposta de cotações ultrapassou o limite.')
            data=json.loads(raw,parse_float=Decimal,parse_constant=lambda value:None)
        except (URLError,OSError,UnicodeError,json.JSONDecodeError):
            raise ValueError('Não foi possível consultar a brapi. Confira a internet e tente novamente. Os preços anteriores foram preservados.') from None
        if not isinstance(data,dict) or not isinstance(data.get('stocks'),list):raise ValueError('A fonte retornou um formato de cotação desconhecido.')
        for row in data['stocks']:
            if not isinstance(row,dict):continue
            symbol=row.get('stock')
            if symbol not in wanted or row.get('currency','BRL')!='BRL':continue
            try:price=decimal_units(row.get('close'))
            except ValueError:continue
            if price>0:found[symbol]=dict(symbol=symbol,price_units=price,checked_at=checked,price_as_of=None,price_source=SOURCE)
        if wanted<=found.keys():break
        total=data.get('totalPages',1)
        if type(total) is not int or page>=min(total,5):break
    return dict(quotes=list(found.values()),missing=sorted(wanted-found.keys()))
