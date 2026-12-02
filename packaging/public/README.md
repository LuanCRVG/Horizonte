# Horizonte

Aplicativo de finanças pessoais para Windows, em português. Dados locais em SQLite,
planejamento por quinzena, investimentos e relatórios. Interface clara/escura,
modo privado e layout adaptado a Full HD, ultrawide e janelas menores.

## Instalar

Baixe o instalador Windows x64 na seção [Releases](https://github.com/LuanCRVG/Horizonte/releases).
Feche o Horizonte antes de atualizar. O instalador atualiza o programa; os dados
ficam separados em `%LOCALAPPDATA%/HorizonteFinancas`. A migração cria backup
preventivo. Nenhum banco pessoal acompanha o instalador ou este repositório.

## Funcionalidades

- Contas a pagar/receber, baixas, parcelas, recorrências e comprovantes opcionais.
- Dia 15, Dia 30 e total do mês; vínculo de quinzenas opcional.
- Relatórios PDF/CSV, orçamentos, desafios e hábito de guardar.
- Carteira com compras/vendas e custo médio ponderado.
- Renda fixa: aplicações, resgates, custos/impostos informados e saldo do extrato.
- Gráficos de patrimônio por registros locais e distribuição por classe/ativo.
- Planejamento de aportes conforme percentuais escolhidos pelo usuário.
- Consulta opcional de preços públicos de fechamento da brapi.
- Aviso de novas versões por GitHub Releases, sem enviar dados financeiros.

## Privacidade

O banco, backups, fotos, credenciais, certificados e arquivos pessoais de importação
ficam fora do repositório. Exemplos e testes são fictícios. O app não possui
credenciais bancárias nem acesso automático ao histórico do ChatGPT. Consultar
atualizações envia apenas uma requisição pública ao GitHub; consultar cotações
usa o catálogo público da brapi. O banco local não é criptografado pelo aplicativo.

## Executar e compilar

Python 3.13, Windows x64:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe main.py --demo --data-dir .demo
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe tools/build_windows.py
```

Para o instalador, instale o Inno Setup 6 e informe `ISCC.exe` ao script
`tools/build_installer.py --compiler CAMINHO/ISCC.exe`. Dependências de terceiros
e suas licenças estão em `docs/TERCEIROS.md` e `packaging/licenses/`.

## Publicar uma atualização

Consulte [o guia de publicação](docs/PUBLICACAO.md). Um commit no GitHub Desktop
versiona o código; o aviso no aplicativo depende de uma **Release estável publicada**
com tag `vX.Y.Z` e o instalador `Horizonte-X.Y.Z-Instalador.exe` anexado.
O aplicativo verifica ao abrir, no máximo uma vez por dia, ou por Configurações.
Ele avisa e abre a página da release; a instalação é uma escolha do usuário.

Esta é a edição pública independente para Windows, sem Radar de investimentos
e sem conexão ou sincronização com celular. Cadastre a carteira manualmente. Disponibilizar o código publicamente não define, por si só,
uma licença para o código próprio; nenhuma licença adicional foi escolhida nesta etapa.
