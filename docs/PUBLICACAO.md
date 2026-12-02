# Publicação Windows no GitHub

O canal de releases é `https://github.com/LuanCRVG/Horizonte`.
Não há servidor financeiro na nuvem; GitHub armazena fontes e instaladores públicos.

## Pasta pública e dados privados

A partir da 1.11.1, esta edição pública é mantida independentemente, sem Radar
e sem conexão com celular. Não sobrescreva esta árvore com o projeto pessoal.
Execute `python tools/prepare_public.py` para auditar e atualizar o manifesto.
A primeira publicação usou uma cópia revisada. Não publique a pasta do projeto
pessoal inteira. A exportação inclui somente fontes Windows, testes fictícios,
documentação selecionada e licenças. Ela recusa chaves, bancos, fotos, importações,
links pessoais de chats, e-mails não aprovados e caminhos pessoais absolutos.
O manifesto contém hashes dos arquivos revisados, sem informações financeiras.

O projeto pessoal e seu histórico/contexto privado continuam separados. A cópia
pública usa um histórico Git novo, sem commits de dados reais. Não copie bancos,
backups ou comprovantes para ela. O `.gitignore` complementa a exportação; não
remove um segredo que já tenha sido commitado. Revise sempre o diff antes do push.

## GitHub Desktop

1. Abra a pasta pública como repositório local.
2. Confira o nome Horizonte e a conta/destino públicos escolhidos.
3. Revise os arquivos em Changes. Use um nome público e e-mail no-reply do GitHub
   para o autor dos commits; não exponha um endereço pessoal.
4. Commit e Push publicam o código. Nunca inclua a pasta local dos dados do app.

## Novas versões

1. Atualize `horizonte/__init__.py` e o padrão de versão em `packaging/horizonte.iss`.
   Migrações só são necessárias quando o formato do banco mudar.
2. Atualize notas de versão e documentação. Execute os testes e confira a interface.
3. Compile o Windows e o instalador. Confira o pacote com dados fictícios e gere SHA-256.
4. Sincronize os fontes revisados com o repositório público e envie o commit.
5. No GitHub, abra Releases > Draft a new release. Crie a tag `vX.Y.Z` no commit
   correspondente. Anexe `Horizonte-X.Y.Z-Instalador.exe`, o ZIP portátil e SHA-256.
6. Confira os arquivos antes de Publish release. Não marque Pre-release para uma
   atualização estável destinada ao público geral.

Um commit ou uma tag isolada não cria o aviso de atualização. O app consulta a
última release estável e oferece o aviso somente quando há versão maior e o
instalador esperado está publicado no mesmo repositório. Ele não executa arquivos
automaticamente. Versões preliminares e URLs de outros sites não são oferecidas.

## Custos e limites

GitHub Free oferece repositórios públicos. GitHub Releases permite distribuir
binários públicos; cada arquivo precisa ficar abaixo de 2 GiB. A compilação local
e a publicação manual dispensam execução paga de integração contínua. O serviço
pode mudar seus limites. A consulta pública à API tem limite por endereço IP;
o app evita consultas automáticas repetidas no mesmo dia e permite desativá-las.

Fontes: https://docs.github.com/en/get-started/learning-about-github/githubs-plans
e https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases.
