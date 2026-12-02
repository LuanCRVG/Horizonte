# Investimentos no Horizonte

Disponível no Windows a partir da versão 1.9.0, em Seu futuro > Investimentos.

## Carteira

Cadastre quantidade, preço médio, preço de referência e setor de cada ativo.
Renda fixa usa valor aplicado e saldo informado. Quantidade zero permite manter
um ativo em acompanhamento sem tratá-lo como posição comprada. O checkbox de
participação define quais ativos poderão receber sugestões dentro de sua classe.

Valores por unidade e quantidades aceitam até oito casas decimais. O total de
cada posição é arredondado em centavos. Sem preço de referência de uma posição
comprada, o patrimônio é parcial e a simulação pede a informação ausente.
Preço médio não é usado silenciosamente como preço de mercado. A diferença
contra custo inclui os custos das compras registradas; não inclui dividendos,
impostos ou dinheiro não cadastrado.

## Compras e vendas (Windows 1.10.0)

Clique em **Registrar compra / venda**, em **Lançamentos > + Lançamento** ou
com o botão direito sobre o ativo. Informe Compra/Venda, classe, código, data,
quantidade, preço unitário, outros custos e observações. Um código novo numa
compra cria o cadastro com quantidade inicial zero; o nome/setor podem ser
complementados depois. Ações, FIIs e ETFs usam unidades inteiras; Exterior e
Criptomoedas aceitam frações. Todos os preços/custos são em reais.

A primeira operação preserva a quantidade/preço médio existentes como posição
inicial. Cadastre novas compras que ainda não estão nessa posição. Para incluir
operações antigas já abrangidas no saldo, ajuste **Posição inicial** para representar
o que havia antes dessas operações. O app não adivinha a data de compras anteriores.

O custo da compra é quantidade vezes preço, arredondado em centavos, mais custos.
O novo preço médio é o custo ponderado dividido pela quantidade total. Uma venda
remove o custo proporcional e calcula venda líquida menos custo removido; não
calcula impostos. Frações racionais preservam o custo no recálculo e evitam
acumular arredondamento a cada venda. Totais apresentados usam centavos.

Em **Lançamentos**, filtre por ativo, edite/exclua uma operação, consulte o gráfico
mensal ou exporte CSV. Cálculos seguem data e ordem de cadastro no mesmo dia.
Editar/excluir reaplica todas as operações posteriores numa transação única;
vendas sem quantidade suficiente são recusadas. A exclusão preserva o registro
anulado para auditoria. Um ativo com histórico não pode ser apagado pelo cadastro.
Quantidade, classe e preço médio derivados ficam protegidos; nome, setor, referência
de preço e participação na simulação continuam editáveis. Ajustes iniciais também
reaplicam e validam o histórico completo. Operações duplicadas por reenvio da mesma
confirmação não são somadas novamente.

O gráfico mostra compras com custos e vendas líquidas de até 12 meses com operações
cadastradas. Posições iniciais sem histórico e preços de mercado passados não são
inventados. Não mede rentabilidade temporal, dividendos ou patrimônio histórico.
Nenhuma ordem, baixa ou transferência é criada nas contas financeiras.
O modo privado também oculta o histórico e os gráficos.

## Renda fixa (Windows 1.11.0)

A classe Renda fixa oferece Aplicação, Resgate e Atualizar saldo no mesmo formulário
ou no botão direito sobre o título. A aplicação aumenta o saldo pelo valor aplicado
e o custo/principal pelo aplicado mais custos. O resgate recebe valor bruto,
custo/principal resgatado e custos/IR/IOF informados no extrato. O saldo diminui pelo
bruto; o resultado realizado é líquido recebido menos custo retirado. No resgate
total, todo o custo restante deve ser informado para encerrar a posição.

Não há cálculo automático de juros ou impostos. Atualizar saldo registra uma
referência do extrato sem alterar o custo. Se houver rendimento que permita um
resgate maior que o saldo anterior, registre primeiro o novo saldo do extrato.
O custo/principal inicial precisa estar conhecido. O saldo inicial fica preservado
e pode ser ajustado pelo botão Posição inicial. Editar/excluir reaplica o histórico
numa transação, recusando resgates inconsistentes. Atualizações de saldo não são
somadas aos totais de aplicações/resgates. O CSV inclui essas operações.

## Evolução do patrimônio e distribuição

O Horizonte guarda fotografias diárias por classe com os valores de referência
conhecidos no acesso à carteira. A última observação de cada mês alimenta o gráfico;
meses anteriores ao primeiro registro não são inventados. Valor aplicado é o custo
das posições restantes, após resgates/vendas. Ganho/perda é referência menos custo,
não rentabilidade ponderada no tempo ou somatório de proventos.

Filtre 3, 6, 12 ou 24 meses e uma classe. A rosca mostra a composição atual por classe;
ao escolher uma classe, mostra seus ativos. Totais sem preço/custo são identificados
como incompletos. Fotografias ficam no banco local e entram em backup e limpeza.

## Cotações

O botão Atualizar cotações consulta o catálogo público de fechamento da
[brapi](https://brapi.dev/docs/acoes/list), por HTTPS. O catálogo é solicitado
sem enviar sua carteira, quantidades ou saldos. Não exige credenciais da corretora
ou acesso ao Google. O serviço externo pode impor limites ou ficar indisponível;
falhas preservam as referências anteriores. Cotações ausentes podem ser informadas
manualmente em reais.

O endpoint informa preços de fechamento e não informa a data do pregão. A tela
mostra a hora da consulta e a fonte, sem chamar esse horário de data da negociação.
Somente cotações correspondentes ao ticker exato e em reais são aceitas.
O saldo de CDB e outros produtos de renda fixa é manual. Não se estima rendimento
sem principal, datas e regras do título. A consulta ocorre apenas ao clicar no botão.

## Planejar o aporte

Escolha o percentual desejado para cada classe, totalizando 100%. Alterações
ficam em prévia até Salvar percentuais e confirmar Sim. Descartar restaura o salvo.
O dinheiro para investir pode ser um valor em reais ou percentual da sobra
de uma quinzena/mês. A sobra reaproveita receitas menos despesas cadastradas,
incluindo recebidos/pagos, sem carregar a outra quinzena ou gerar recorrências.
Sobra negativa ou zero disponibiliza zero para o aporte percentual.

Para cada classe, o algoritmo compara o valor atual com sua meta sobre
patrimônio + aporte. Diferenças negativas são zeradas. O aporte é dividido
proporcionalmente entre as diferenças positivas. Maiores restos distribuem
os centavos finais sem exceder o aporte. Assim, não sugere vender posições
nem reforçar uma classe que já ultrapassa a meta após o aporte.

Dentro de cada classe, usa a mesma regra com os pesos dos ativos participantes.
Peso 1 significa objetivos iguais; peso 2 representa o dobro de participação
desejada. Sem ativo selecionado, mostra que é preciso escolher um destino;
nenhum ticker novo é inventado. Pesos e percentuais são decisões do usuário,
não uma análise fundamentalista da qualidade de cada ativo.

Ações, FIIs e ETFs brasileiros usam unidades inteiras na estimativa de compra.
Valores que não compram outra unidade ficam na coluna Fica reservado. A soma
dos valores destinados aos ativos, inclusive destinos ainda não escolhidos,
é exatamente o aporte. A simulação não modifica a carteira nem movimenta o caixa.

## Radar e importação

O executável não possui acesso permanente ao histórico do ChatGPT. Um arquivo
`horizonte.investments.v1` preparado a partir da conversa pode ser conferido e
importado. A prévia permite desmarcar registros antigos. Posições existentes
são preservadas por padrão; atualizar exige escolha explícita e confirmação.
Ticker único impede duplicar posições. Posições excluídas da importação ficam
sinalizadas, pois os resultados só consideram o que foi cadastrado.

Arquivos de carteira preparados para uma pessoa não são incorporados ao instalador,
à demonstração ou ao pacote de fontes. A planilha de referência é apenas fonte
da estrutura/lógica; seus valores de exemplo não são importados como posições reais.

## Dados e compatibilidade

A migração v9 acrescentou investment_positions. A v10 acrescentou investment_trades
e os campos da posição inicial, preservando as posições anteriores sem inventar
compras históricas. A v11 acrescenta histórico de renda fixa e fotografias do
patrimônio. As outras tabelas financeiras são mantidas.
Há backup preventivo antes da migração. Backups/restauração e Zerar dados
incluem posições, histórico e preferências de investimentos. Essa área não altera as
preferências de Guardar e aproveitar, baixas, saldos ou transferências.
O Android e o protocolo de sincronização existentes não foram alterados;
os investimentos ainda não são enviados ao celular.

Fonte e contrato de preços: https://brapi.dev/docs/acoes/list.
É usada a listagem pública de ativos da B3, sem chave. A consulta baixa o
catálogo de mercado; não envia a carteira ou a lista de posições do usuário.
Falhas preservam as referências anteriores. O serviço pode mudar sua cobertura,
limites e disponibilidade; o cadastro manual em reais permanece disponível.
