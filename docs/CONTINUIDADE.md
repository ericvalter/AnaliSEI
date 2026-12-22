# Continuidade do desenvolvimento — AnaliSEI

Registro de passagem em **17/12/2026**, para outro agente continuar sem perder as decisões e os limites combinados com o usuário.

## 1. Onde está a versão funcional

- Repositório: https://github.com/ericvalter/AnaliSEI
- Branch de desenvolvimento: `feature/catalogo-importacao-pdf`.
- Base de código desta passagem: [60d0e7c](https://github.com/ericvalter/AnaliSEI/commit/60d0e7c9e27b63688b17414cec0bee15d6daacdf), versão **0.2.0**.
- A documentação de passagem é posterior a essa base. Conferir o HEAD atual antes de continuar.
- Na conferência de 17/12/2026, a branch padrão `main` estava em `1cc856cd733a6d44a96a9b6b9282a3a39229c4e1`, anterior à implementação. Não trabalhar sobre a `main` supondo que seja equivalente à branch funcional.

Para uma cópia nova:

```sh
git clone --branch feature/catalogo-importacao-pdf https://github.com/ericvalter/AnaliSEI.git
cd AnaliSEI
```

Em uma cópia existente, conferir `git status`, branch e histórico antes de atualizar; preservar modificações locais. Este guia não autoriza descartar trabalho nem fazer merge indiscriminado.

## 2. Objetivo e estágio

Aplicação web para reunir vários processos SEI em uma área de análise e, progressivamente, organizá-los por documentos, assuntos, participantes e eventos, com fontes rastreáveis.

Entradas atuais: cadastro de processo, importação de PDFs e inventário público da Anatel. O cadastro por si só não inicia consulta remota. A aplicação já tem catálogo, leitor e busca de PDFs, anotações e separação manual de documentos; a v0.2 acrescentou inventário e leitor textual sob demanda.

O usuário confirmou funcionamento do aplicativo e do caminho que usa o link público da listagem. A integração da verificação da Anatel continua pendente. Não existe uma versão 0.2.1 publicada nem extensão de navegador entregue nesta passagem.

## 3. Decisões e seus motivos

| Decisão | Motivo e consequência |
|---|---|
| Uma área de análise reúne vários processos | O trabalho precisa cruzar documentos de processos relacionados, mantendo o vínculo e a origem de cada evidência. |
| Preservar PDFs originais e registrar SHA-256 | Permitir conferir as fontes; extração/OCR e edições de segmentação não alteram o arquivo original. |
| Mostrar cobertura por arquivo/página | PDFs importados podem ser incompletos; páginas processadas e páginas com texto útil são medidas distintas. |
| Fila persistente e retomada | Fechar o navegador ou reiniciar componentes não deve perder o trabalho; tarefas são reconciliadas a partir do banco. |
| Excluir importação com confirmação | O usuário pediu apagar o antigo para poder importar novamente, inclusive após falha. Observações e segmentações da importação são removidas junto. |
| Inventário antes do teor | Pedido explícito para otimizar armazenamento e evitar baixar tudo antes de saber o que interessa. |
| Texto HTML sob demanda, sem conversão automática em PDF | Muitos documentos são nativamente textuais; preservar tabelas e referência da consulta sem duplicação desnecessária. |
| Cache comprimido temporário + salvar offline explicitamente | Equilibrar espaço, consultas repetidas e preservação de versões escolhidas. Versões salvas não entram na cota temporária. |
| Link público da listagem como alternativa funcional | A pesquisa por número exige verificação na instalação observada; o link obtido pelo usuário permite continuar sem tentar resolver o desafio automaticamente. |
| Porta externa 8001, acesso em loopback | Já existe outro projeto usando 8000. A porta interna Docker continua 8000. |
| Docker e `iniciar.bat` sem Docker | Em 18/12/2026 o usuário pediu rodar sem a VM do WSL, que consumia recursos do PC, e escolheu um `iniciar.bat` (como no aplicativo de perícia dele). O Docker continua disponível. |
| Automatização limitada à verificação | O usuário corrigiu expressamente o escopo; o restante do fluxo deve permanecer como está. |

A exclusão de PDF remove os registros daquela importação, **não** os bytes no arquivo de originais: o mesmo hash pode ser compartilhado por outra análise ou importação simultânea. Ainda não existe coleta de arquivos órfãos nem exclusão física garantida.

## 4. O que já foi entregue

### PDFs e catálogo

- Áreas de análise, cadastro de processos e vínculos entre eles.
- Importação em lote de até 20 PDFs; padrão de 50 MB e 1.000 páginas por arquivo.
- Validação de PDF, senha, limite e duplicidade por hash na análise.
- Extração por página e OCR em português quando necessário, incluindo página digitalizada com rodapé textual.
- Estados persistentes, progresso, cobertura, recuperação de tarefas e tentativa seletiva.
- Busca sem acentos; pesquisa linguística em português no PostgreSQL.
- Leitor PDF.js, abertura na página física da fonte, segmentação manual e sugestões conservadoras por rodapés SEI.
- Observações por arquivo/página, preservadas ao alterar a segmentação; controle de revisão de edição concorrente.
- Exclusão com confirmação na interface, inclusive no fluxo de duplicidade; reimportação cria registros e processamento novos.

Houve uma falha de PDF que parava em 5/242 páginas, com Celery indicando sucesso. Foi corrigida a ocultação de falhas e acrescentado tratamento de NUL/caracteres Unicode inválidos no texto derivado. A incompatibilidade com PostgreSQL foi reproduzida com dados sintéticos; **não se comprovou que ela fosse a causa exata do arquivo do usuário**. O original permanece intacto, e falhas passam a registrar etapa/página sem despejar texto dos autos nos parâmetros SQL.

### Inventário Anatel e texto

- Consulta explícita de um ou vários processos Anatel já vinculados à análise, até 20 por solicitação.
- Link público opcional para um processo; reutilização do último link de consulta concluída ou parcial enquanto continuar válido.
- Metadados, data, origem, itens públicos/restritos e processos relacionados. Um relacionado não é incorporado automaticamente.
- Histórico com snapshots comprimidos, comparação de metadados e identidades estáveis. Mudanças de URL de sessão não contam sozinhas como mudança documental.
- Divergência de contagem gera consulta parcial. Só uma listagem completa marca itens anteriores como ausentes; falhas preservam o inventário.
- Leitura explícita de HTML com texto/tabelas sanitizados. O hash identifica a representação recebida, sem substituir a autenticação de um original assinado.
- Cache comprimido de 25 MB por análise e 24 h por padrão; limites configuráveis. Limpeza/expiração preservam versões salvas.
- Salvamento de versão textual offline com origem, data e hash; leitura das versões salvas mesmo com a origem indisponível.
- Busca do inventário apenas em metadados; o teor HTML ainda não é indexado para pesquisa.
- Abertura no SEI e conciliação com PDF já importado quando houver mesmo processo e número SEI explícito.
- PDFs/anexos externos não são baixados automaticamente pelo conector.

## 5. Próxima prioridade: somente a verificação da Anatel

Pedido mais recente: **“não da para incorporar essa verificação da anatel no nosso aplicativo?”**

Restrição anterior, ainda válida: **“a unica automatizaçao qu quero é a da verificação o resto deixa ocmo esta”**.

Uma proposta de extensão Chrome/Edge chegou a ser iniciada localmente e foi descartada após essa correção. Não integra o repositório, não foi publicada e não deve ser retomada como uma funcionalidade aprovada.

### O que se sabe

- A pesquisa pública observada usa Cloudflare Turnstile. O conector reconhece o desafio antes de submeter a pesquisa e retorna `interaction_required`.
- A alternativa atual funciona: o usuário conclui a consulta no site oficial, abre a página com os documentos e informa esse link ao aplicativo. O link pode expirar ou ser invalidado; não há promessa de “verificar uma única vez para sempre”.
- Abrir uma janela comum do navegador não compartilha automaticamente a sessão com o cliente HTTP do backend.
- Na observação técnica registrada em 17/12/2026, a página de pesquisa retornou HTTP 200 com `X-Frame-Options: SAMEORIGIN`. Isso impede presumir que um iframe em localhost possa incorporar a página. Revalidar os cabeçalhos na implementação; não remover a proteção.
- Copiar o widget Cloudflare para localhost não garante validação para a Anatel: a configuração e a validação pertencem à origem.
- Não houve prova de integração da verificação em navegador controlado nem de compatibilidade desse mecanismo com a proteção da Anatel.

### Achados de 18/12/2026 no código público do módulo

Lido o [mod-sei-pesquisa](https://github.com/anatelgovbr/mod-sei-pesquisa) no commit `c72211a` (24/11/2026):

- A verificação é conferida no servidor da Anatel (`CaptchaSEI::verificar()`) ao enviar a pesquisa e a primeira página do resultado AJAX.
- O link de `md_pesq_processo_exibir.php` sai com parâmetros criptografados e assinatura (`assinarLink`). Por isso o backend lê a listagem apenas com esse link, sem cookies. O resultado útil da verificação é, na prática, esse link.
- A pesquisa preenche o número a partir do formulário enviado; não há parâmetro de URL documentado para pré-preencher o número.
- O ambiente do agente não alcança `sei.anatel.gov.br`; os cabeçalhos (`X-Frame-Options`) não foram reconferidos nessa data.

Conclusão: o aplicativo não pode concluir a verificação por conta própria de forma legítima. O usuário escolheu simplificar a passagem do link, mantendo a verificação humana na página oficial; a alternativa de navegador controlado foi apresentada e não escolhida.

### Prova entregue: passagem do link simplificada

Somente interface (`frontend/src/SeiInventory.tsx`); backend, contratos e validações do conector inalterados:

- **Abrir pesquisa pública** com processo selecionado copia o número para a área de transferência e mostra a orientação. A API de área de transferência exige contexto seguro: em `http://analisei:8001` o número é exibido para cópia manual.
- Colar no campo **Link público da listagem** um endereço `https://sei.anatel.gov.br/.../md_pesq_processo_exibir.php` inicia a consulta na hora. A conferência no navegador é só um atalho; o backend continua validando host, rota e número do processo.
- Endereço que não parece listagem mostra aviso, sem bloquear o envio manual.
- Quadro **processos aguardam verificação**, a partir da última consulta de cada processo com `interaction_required`, com **Abrir pesquisa e copiar número** e **Informar link** (seleciona o processo e foca o campo).

Verificações executadas no ambiente do agente em 18/12/2026: 53 testes backend passaram e 1 foi pulado (Tesseract sem idioma inglês); Ruff; build e formatação do frontend; `browser_smoke.py`; `browser_sei.py` ampliado para cópia do número, aviso de link inválido, **Informar link**, consulta ao colar e saída do quadro de pendências. O teste de navegador usa respostas SEI sintéticas e substitui a página oficial por uma página local; não houve consulta real à Anatel.

Pendente: uso real pelo usuário na Anatel com essa interface; medir se reduz o esforço no lote.

### Lote por resultados colados (18/12/2026)

O usuário avaliou que uma verificação por processo inviabiliza a carga em lote. No módulo: a verificação é cobrada por pesquisa (não por processo); o resultado traz até 50 processos por página, cada um com seu link de listagem assinado; a pesquisa livre aceita operadores. O servidor deixa de cobrar a verificação nas chamadas AJAX de paginação (`isPaginacao`); **não usar isso a partir do backend**, pois seria contornar a proteção.

Entregue, com escolha explícita do usuário:

- `POST /api/v1/analyses/{id}/sei-collections/from-results` com `{markup}` (HTML colado, até 4 MB). `result_links` em `sei_connector.py` extrai âncoras cujo texto é um número de processo e cujo `href` passa por `safe_url` para `md_pesq_processo_exibir.php`. Enfileira apenas processos Anatel da análise (até 50), com o link de cada um; responde `matched`, `missing` e `ignored`. Nenhuma requisição à origem na extração.
- Tela: campo **Carregar vários processos de uma vez**, que lê `text/html` da área de transferência. Conteúdo só em texto puro gera orientação para copiar direto do navegador.
- Testes: dois testes backend (lote, links externos ignorados, nenhuma pesquisa/verificação feita pelo backend, reutilização em nova atualização do lote; colagem sem links ou sem processos da análise) e etapa no `browser_sei.py` com colagem sintética. 55 testes backend passaram, 1 pulado (Tesseract inglês).

Depois, a pedido do usuário (“não daria só para colar os números?”), o mesmo quadro ganhou: campo de números (formatados ou 17 dígitos), que cadastra os ausentes como processos Anatel pela rota existente; botão **Copiar pesquisa e abrir Anatel**, que monta `A ou B ou C` (o módulo converte `ou` em OR em `formatarOperadores`), copia para a área de transferência e abre a página oficial. O usuário cola, verifica e envia a pesquisa; o aplicativo não envia nada à Anatel nessa etapa. Teste em `browser_sei.py`.

Não verificado com a Anatel real: se a pesquisa livre com vários números ligados por OU retorna todos; se a cópia (Ctrl+A/Ctrl+C) no navegador do usuário preserva os `href`; por quanto tempo os links assinados continuam válidos (não há prazo no código lido).

### Textos e download a partir do cartão do processo (18/12/2026)

A pedido do usuário (após importar em lote, o cartão só tinha “Ver documentos”, que leva aos PDFs):

- Cartão de processo Anatel ganhou **Ver textos**, que abre o Inventário SEI já filtrado pelo processo. O antigo “Ver documentos” passou a se chamar **Ver PDFs**.
- **Baixar** na lista do inventário e no leitor: salva um arquivo `.html` com o texto sanitizado já obtido, cabeçalho com número SEI, processo, data da consulta, SHA-256 e link de origem. Usa a versão salva offline quando existir (funciona com a origem indisponível); senão faz a mesma leitura sob demanda de “Ler texto”. Um documento por clique; nada é baixado em lote.
- PDFs/anexos não textuais continuam sendo baixados pelo usuário na página oficial (“Abrir no SEI”); o erro de leitura orienta isso. O conector não baixa binários.
- Teste: `browser_sei.py` cobre download no leitor e na lista, e o filtro por **Ver textos**.

### Tramitação do processo (18/12/2026)

A pedido do usuário (ver quantas vezes o processo passou em cada unidade e o que aconteceu com ele):

- **Origem:** a mesma página `md_pesq_processo_exibir.php` já lida pelo inventário traz a tabela `tblHistorico` (Data/Hora, Unidade = sigla com nome completo no `title`, Descrição; `tr.andamentoAberto` marca unidades com o processo aberto). É o histórico externo, do mais recente para o mais antigo, e só aparece quando a Anatel habilita a lista para processos públicos/restritos. Nenhuma requisição extra: `parse_activities` lê a tabela na mesma consulta.
- **Armazenamento:** coluna `sei_collections.activities` (migração `9d3f1c7a5e21`), JSON comprimido. `NULL` = consulta anterior a esta versão (pedir atualização); `null` empacotado = a página não exibiu andamentos.
- **Resumo** (`app/tramitacao.py`, `GET /analyses/{id}/processes/{pid}/tramitacao`): uma passagem começa no primeiro andamento da unidade enquanto ela não está com o processo e termina em “Conclusão … do processo na unidade”; sem conclusão, conta até agora, salvo se a página marcar a unidade como não aberta (aí termina no último andamento dela). Remessas vêm de “Processo remetido pela unidade X” (ou da unidade do andamento anterior). É estimativa; a tela diz isso.
- **Tela:** botão **Tramitação** na linha do processo Anatel abre janela com Resumo por unidade (passagens, tempo total, maior permanência, primeiro/último andamento, aberto), Mapa com três formas à escolha (`TramitacaoMapas.tsx`, pedido do usuário por algo mais didático): **Percurso** (paradas numeradas na ordem, datas, dias e selo de volta), **Rede** (cada unidade uma vez, tamanho pelo tempo, setas numeradas e lista das remessas) e **Raias** (uma raia por unidade, o processo sobe e desce a cada remessa; retornos em laranja), Linha do tempo (faixa por unidade com barras das passagens e pontos dos andamentos) e lista de Andamentos filtrável.
- **Não feito:** alertas automáticos (idas e voltas, gargalos, sobrestamento) ficaram de fora por escolha do usuário. Validado só com fixture sintética no formato do código do mod-sei-pesquisa; falta conferir com a página real da Anatel (texto exato das descrições e se a lista aparece).

### Pesquisa nos textos (18/12/2026)

Pedido do usuário: um módulo de pesquisa textual nos textos disponíveis.

- **Tela:** item **Pesquisa nos textos** no menu. Campo de pesquisa, filtro por processo, origem (PDFs e textos SEI, só PDFs, só textos SEI) e opção **Incluir variações da palavra** (ligada por padrão). Resultado por documento, com origem, processo, número SEI, páginas (PDF), número de ocorrências e até três trechos com os termos destacados. Clicar abre o PDF na página da primeira ocorrência ou o texto SEI com as ocorrências destacadas e rolagem até a primeira.
- **Sintaxe:** todas as palavras precisam aparecer no documento (no PDF, somando as páginas do documento); `"frase exata"`; `ou`/`OR` entre alternativas; `-palavra` exclui. Acentos e maiúsculas ignorados; palavras comuns (de, da, para…) fora de aspas são ignoradas.
- **Variações:** radical simples do português em `backend/app/text_search.py` (plural, gênero, -ção/-ções, -ado/-ida, infinitivo). Funciona igual em SQLite e PostgreSQL, sem depender do dicionário do PostgreSQL. Pode trazer falsos positivos de mesmo radical (ex.: “multa” → “multi…”); desligar a opção restringe à palavra exata.
- **Alcance:** páginas lidas dos PDFs importados e textos SEI já abertos (cache temporário válido) ou salvos offline, sempre a versão mais recente disponível do item. Nada é consultado na Anatel. A tela informa quantas páginas e textos foram pesquisados e quantos documentos do inventário (com link) ainda não tiveram o texto aberto. Cache vencido deixa de ser pesquisado.
- **Contrato:** `GET /api/v1/analyses/{analysis_id}/text-search?q=&process_id=&origin=all|pdf|sei&variations=true&offset=&limit=`. Pesquisa em Python sobre o texto (pré-filtro no banco para PDFs); até 500 documentos por pesquisa. Sem medição de desempenho com acervo grande.
- **Testes:** `backend/tests/test_text_search.py` (normalização, radical, sintaxe, PDF com páginas e marcações, texto SEI em cache/vencido/salvo, cobertura) e etapa em `browser_sei.py` (pesquisa no texto salvo com a origem fora do ar, abrir com destaque, exclusão). Dados sintéticos; não testado com processos reais.

### Guardar processo offline (18/12/2026)

A pedido do usuário ("guarde os processos para consulta offline para não ter que consultar toda hora"), o Inventário SEI ganhou o botão **Guardar processo offline** (ou **Guardar processos offline** com "Todos os processos" selecionado). Escolha do usuário: só o botão; abrir um texto continua não salvando automaticamente.

- `GET /sei-offline?process_id=` conta os documentos textuais presentes e com link (`access=linked`) e lista os ainda sem versão salva atual. `POST /sei-items/{id}/offline` lê pelo mesmo caminho de "Ler texto" (reaproveita cache) e marca a versão como salva. Arquivo externo/indisponível volta `saved: false` e o lote segue; recusa da origem (`interaction_required`) interrompe com 409.
- O frontend percorre a lista um documento por vez, com pausa de 300 ms, progresso "Guardando X de Y… Parar" e resumo. Repetir continua de onde parou. PDFs e anexos continuam sendo baixados pelo usuário no SEI.
- Mudança de comportamento: uma versão salva agora responde a "Ler texto" sem nova requisição mesmo depois do prazo do cache. Ela só é relida quando a atualização da listagem marca o item como alterado (`expires_at = 0`), e então a nova versão é obtida sem apagar a antiga.
- Testes: dois testes backend novos e etapa no `browser_sei.py` (respostas sintéticas). Não testado na Anatel real; a validade dos links assinados durante um lote longo não foi medida.

### Textos baixados automaticamente (18/12/2026)

O usuário relatou que o botão não estava baixando os textos (causa não reproduzida aqui: sem acesso à Anatel) e pediu: "Baixe todos os textos assim que o processo entrar no AnaliSEI ou quando for atualizado, informe o tamanho do espaço em HD". Agora `collect_inventory` grava a listagem e, no mesmo trabalho, chama `keep_process_texts`: lê cada documento textual sem versão salva atual (pausa `SEI_TEXT_PAUSE`, padrão 0,3 s; lease renovado a cada documento), mantém a consulta em "Consultando" com "Baixando textos SEI: X de Y" e termina com "Textos guardados offline: N de M (T no disco)", arquivos pulados, falhas e interrupção por recusa da origem. Falha nos textos não apaga nem invalida o inventário. `GET /sei-offline` informa `bytes`, `estimated_bytes` (média dos salvos × total) e `analysis_bytes`; o tamanho é o dos textos comprimidos no banco. O botão virou "Baixar textos que faltam" e só aparece quando falta algum. No modo local (um só processo de fundo), PDFs importados esperam os textos terminarem. Os testes de backend desligam o download automático (`conftest`), exceto os dois testes dedicados.

### Espaço em disco (18/12/2026)

Pedido do usuário: ver a situação atual do espaço usado depois dos downloads (não o andamento). A barra lateral mostra o quadro **Espaço em disco** (`frontend/src/DiskUsage.tsx`), atualizado a cada 15 s e ao voltar para a janela, com `GET /api/v1/storage`: total (banco + PDFs originais), textos SEI salvos (quantidade e tamanho comprimido), PDFs importados, cache temporário (se houver) e espaço livre no disco da pasta de dados. SQLite soma o arquivo e `-wal/-shm/-journal`; PostgreSQL usa `pg_database_size`. A mensagem de falhas dos textos agora inclui os motivos mais frequentes e cada falha vai para a janela do iniciar.bat.

### Pasta dos dados e mudança de local (18/12/2026)

O quadro **Espaço em disco** mostra a pasta dos dados, **Abrir pasta** (Explorador do Windows, `POST /api/v1/storage/open`) e **Mudar local**. A mudança só é agendada: `POST /api/v1/storage/move` valida (caminho absoluto, fora da pasta atual, pasta nova ou vazia, gravável, espaço livre ≥ 1,1 × total) e grava `%LOCALAPPDATA%\AnaliSEI\mudar-dados-para.txt`; `DELETE` cancela. Na próxima abertura, com o app fechado, `iniciar.ps1` copia com robocopy, confere quantidade e bytes, grava o novo caminho em `local-dos-dados.txt` e mantém a pasta antiga (nada é apagado). Se algo falhar, continua na pasta antiga e remove o pedido. Disponível só no modo iniciar.bat (`ANALISEI_HOME` definido e SQLite). `exportar-dados-do-docker.bat` continua gravando na pasta padrão. Bloco de mudança testado com pwsh 7 no Linux (robocopy simulado); não testado no Windows real.

### Atores e partes interessadas (22/12/2026)

Pedido do usuário: identificar os atores responsáveis pelo processo, as partes interessadas e o que elas são.

- **Tela:** item **Atores e partes** no menu (um bloco por processo) e botão **Atores** na linha do processo. Grupos: Partes interessadas, Responsáveis, Representantes, Unidades e Outros citados. Cada ator mostra tipo, papéis, cargo, CNPJ, documentos e período; ao abrir, cada papel traz o trecho e o documento de origem (abre o texto com o nome destacado ou o PDF na página).
- **Cadastro do SEI:** `parse_header` lê a tabela `tblCabecalho` (Autuação) da mesma página da listagem: tipo, data e **Interessados** (um por `<br>`). Nova coluna `sei_collections.header` (migração `c7a2e94b6d13`). `NULL` = consulta anterior a esta versão; a tela pede para atualizar o processo.
- **Textos** (`backend/app/atores.py`): regras sobre os textos SEI disponíveis e páginas de PDF: assinatura eletrônica (nome, cargo, data; "Usuário Externo" vira representante), rótulos ("Interessado:", "Autuada:", "Relator:", "Representante legal:"…), endereçamento de ofícios, OAB e CNPJ. Quem assina Despacho Decisório, Decisão, Acórdão ou Ato aparece como "Assinou decisão". Unidades vêm dos andamentos e da listagem. Sem IA e sem requisição à origem.
- **Reunião de nomes:** só nome igual (sem acentos, maiúsculas e variação de S.A./Ltda.) ou mesmo CNPJ; nomes parecidos não são unidos. CPF não é extraído. O tipo é deduzido do nome; sem indício, "Tipo não identificado".
- **Contrato:** `GET /api/v1/analyses/{id}/atores?process_id=`. O resultado fica guardado (ver "Análises guardadas"). Até 25 fontes por ator.
- **Limites:** validado só com dados sintéticos; falta conferir com páginas e documentos reais da Anatel.

### Atores agrupados por processo (22/12/2026)

O usuário pediu que o topo da identificação seja o processo. A tela lista os processos da análise; fechado, cada um já mostra suas partes interessadas (nome, tipo e papéis); aberto, mostra todos os grupos, as fontes e a correção manual. PDFs sem processo vinculado aparecem em um bloco próprio no fim. Filtros por nome e tipo listam só os processos com correspondência. Um ator de vários processos aparece em cada um, com o aviso de onde mais o mesmo nome consta.

- `GET /analyses/{id}/atores/processos` traz o resumo por processo, sem fontes; `GET .../atores?process_id=` continua trazendo o detalhe (`sem-processo` para os PDFs não vinculados).

### Correção manual dos atores (22/12/2026)

Pedido do usuário. Ao abrir um ator: **Confirmar**, **Corrigir** (nome, tipo, papel, cargo), **Juntar com outro** e **Descartar**, todos reversíveis. A correção fica na tabela `actor_reviews` (migração `e1b64f0d8a37`) e é aplicada por cima da identificação, que não é alterada: sobrevive a novas consultas e o texto de origem de cada papel continua visível.

- `PUT /analyses/{id}/atores/revisao` com `keys` (nomes normalizados do ator, vindos da listagem) e `status` `confirmed|corrected|discarded|joined`; `DELETE .../revisao/{id}` desfaz. Uma correção por ator; a nova substitui a anterior.
- Vale para toda a análise, não por processo. O papel corrigido substitui todos os papéis identificados daquele ator.
- Não há inclusão manual de um ator que não foi identificado.

### Ordenar processos por tempo e movimentação (22/12/2026)

Pedido do usuário. A tela **Processos** mostra, em cada linha, os dias de duração e o número de envios entre unidades, e o controle **Ordenar por** alterna entre Número (padrão), **Mais longos** e **Mais movimentados**, do maior para o menor. O outro critério desempata.

- `GET /analyses/{id}/tramitacao` (`measure` em `app/tramitacao.py`) usa os andamentos já guardados na consulta mais recente de cada processo; nada é consultado na Anatel.
- **Tempo:** do primeiro andamento até agora ou, se nenhuma unidade está mais com o processo, até o último andamento. **Movimentação:** soma das remessas entre unidades, as mesmas setas do mapa da tramitação; não é o total de andamentos, que aparece ao passar o mouse.
- Processo sem andamentos lidos mostra “—” e vai para o fim, com aviso da quantidade. Valem as estimativas e os limites da seção de tramitação.
- **Testes:** `test_tramitacao.py` e etapa em `browser_sei.py`, com dados sintéticos.

### Assunto principal dos processos (22/12/2026)

Pedido do usuário: "pela busca textual fazer uma análise de qual principal assunto/demanda está sendo tratado".

- **Tela:** item **Assuntos** no menu, com o processo no topo: assunto principal, temas e quantidade de documentos que o indicam. Aberto, mostra a frase que descreve a demanda, os trechos com a fonte, os outros assuntos e as expressões recorrentes (o clique leva à Pesquisa nos textos). Na tela **Processos**, o assunto identificado aparece quando o objeto não foi informado; não é gravado no cadastro.
- **Regras** (`backend/app/assuntos.py`), sem IA e sem requisição à origem, sobre os textos SEI disponíveis e páginas de PDF: campo ou seção "Assunto", "Ementa", "Objeto", frases de apresentação ("Trata-se de…", "O presente Informe tem por objetivo…") e pedidos ("vem requerer…"). Vale a primeira de cada origem por documento.
- **Escolha do principal:** frases parecidas (radicais em comum) são reunidas; o peso soma a origem (assunto 5, ementa 4, objeto e descrição 3, pedido 2) por tipo de documento, e repetições no mesmo tipo contam em escala logarítmica. Frases só com palavras genéricas ("Resposta ao Ofício nº…") perdem peso. Se o segundo assunto chega a 80% do primeiro, a tela avisa.
- **Temas:** vocabulário fixo de telecomunicações e gestão (`THEMES`); conta quando está no assunto ou aparece três vezes ou mais no texto.
- **Contrato:** `GET /api/v1/analyses/{id}/assuntos`. O resultado fica guardado (ver "Análises guardadas"); a primeira leitura leva cerca de 20 ms por texto de 25 KB no ambiente do agente. `available_texts`, em `atores.py`, é a leitura comum aos dois recursos.
- **Limites:** validado só com dados sintéticos; falta conferir com documentos reais da Anatel. Não há correção manual do assunto.

### Análises guardadas (22/12/2026)

Pedido do usuário: as análises de **Assuntos** e **Atores e partes** não devem rodar de novo a cada clique.

- Tabela `saved_results` (migração `f2a7d58c1b94`), um resultado por processo e tipo de análise, comprimido, no mesmo banco. Vale também depois de fechar e reabrir o aplicativo.
- **Quando refaz** (`backend/app/resultados.py`): a assinatura reúne os textos disponíveis, a listagem, os PDFs e sua separação, as correções de atores e o código das regras. Se algo muda, só o processo afetado é refeito, e só os textos novos são lidos; os achados dos demais ficam guardados junto. Correção de ator refaz a reunião dos atores da análise, sem reler textos. Mudança no código das regras relê tudo uma vez, sem número de versão para manter.
- O detalhe dos atores de um processo é remontado uma vez por dia, sem reler textos, porque informa há quantos dias as unidades estão com o processo.
- Medição sintética no ambiente do agente (4 processos, 500 textos): assuntos de 9,8 s para 0,02 s; atores de 1,0 s para 0,01 s.

### Como continuar

1. Preservar a v0.2 funcional e o caminho pelo link público.
2. Fazer uma prova de viabilidade isolada da etapa de verificação, usando a página oficial e intervenção humana quando exigida.
3. Verificar se o contexto de navegador necessário para concluir a verificação pode ser usado de forma legítima pelo fluxo existente. Documentar exatamente o que permanece no navegador e como a consulta posterior funcionaria; não tratar abertura de popup como prova de compartilhamento de sessão.
4. Se um componente adicional ou mudança de fluxo for indispensável, explicar a consequência ao usuário antes de ampliar a solução.
5. Validar sucesso, nova solicitação de verificação, expiração, cancelamento e indisponibilidade. Uma tentativa bloqueada é um resultado inconclusivo/negativo, não uma integração concluída.

Não contornar desafios, forjar/repetir tokens, exportar cookies do navegador do usuário, copiar o widget como se fosse da aplicação ou ampliar isso para automação de navegação/coleta/download.

Referências técnicas para revalidar a hipótese:

- [Módulo público de pesquisa SEI da Anatel](https://github.com/anatelgovbr/mod-sei-pesquisa)
- [Turnstile: modos do widget](https://developers.cloudflare.com/turnstile/concepts/widget/)
- [Turnstile: configuração de hostnames](https://developers.cloudflare.com/turnstile/additional-configuration/hostname-management/)
- [Turnstile: validação no servidor](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/)
- [X-Frame-Options](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Frame-Options)

O código público do módulo não prova que uma API ou mecanismo de integração esteja habilitado na instalação em uso.

## 6. Mapa técnico

| Local | Responsabilidade |
|---|---|
| [backend/app/main.py](../backend/app/main.py) | API de análises, processos, PDFs, busca, segmentação, observações, nova tentativa e exclusão |
| [backend/app/models.py](../backend/app/models.py) | Analysis, Process, Source, Document, Page, Job, Note e entidades de inventário/conteúdo SEI |
| [backend/app/processing.py](../backend/app/processing.py) | Extração/OCR, normalização, retomada e tratamento de falhas |
| [backend/app/worker.py](../backend/app/worker.py) | Tarefas Celery e trabalhador local persistente; reconciliação periódica |
| [backend/app/sei_connector.py](../backend/app/sei_connector.py) | HTTP Anatel, limites/rotas, identificação de desafio, interpretação da listagem e sanitização textual |
| [backend/app/sei_service.py](../backend/app/sei_service.py) | Fila/lease do inventário, snapshots, diferenças, cache e preservação offline |
| [backend/app/sei_routes.py](../backend/app/sei_routes.py) | Contratos de consulta, listagem, leitura, versões salvas e limpeza por análise |
| [backend/app/config.py](../backend/app/config.py) | Configuração de execução, limites e cache |
| [backend/migrations/](../backend/migrations/) | Esquema inicial e migração aditiva de inventário |
| [frontend/src/App.tsx](../frontend/src/App.tsx) | Fluxo principal, catálogo PDF, importação, exclusão e navegação |
| [frontend/src/SeiInventory.tsx](../frontend/src/SeiInventory.tsx) | Inventário, estados, histórico, link público e leitor textual |
| [frontend/src/PdfReader.tsx](../frontend/src/PdfReader.tsx) | Leitor PDF.js |
| [frontend/src/api.ts](../frontend/src/api.ts) | Cliente e tipos da API |
| [compose.yaml](../compose.yaml), [infra/Dockerfile](../infra/Dockerfile) | PostgreSQL, Redis, API, worker, scheduler e volumes |
| [scripts/configurar-endereco.ps1](../scripts/configurar-endereco.ps1) | Associação opcional do nome analisei no Windows |
| [backend/tests/](../backend/tests/) | Testes automatizados e de navegador com dados sintéticos |

Backend: Python 3.12+, FastAPI, SQLAlchemy/Alembic, pdfplumber e Tesseract. Frontend: React/TypeScript/Vite e PDF.js. Docker usa PostgreSQL e Celery/Redis; desenvolvimento sem Docker usa SQLite e `python -m app.worker`.

Contratos SEI sob `/api/v1/analyses/{analysis_id}`: `sei-collections`, `sei-items`, leitura `sei-items/{item_id}/read`, versões `contents/{content_id}`, preservação `keep` e limpeza `sei-cache`. Ler os esquemas nas rotas antes de mudar contratos.

Cuidados internos: coleta HTTP fora de transação longa; token/lease protege reivindicação e conclusão; a leitura valida identidade do documento e alterações concorrentes de metadados. O parser usa a estrutura observada das tabelas e não deve confiar cegamente em atributos de rótulo de coluna. Manter respostas limitadas e testes sintéticos quando a origem mudar.

## 7. Execução e diagnóstico no Windows

Na pasta com `compose.yaml`, com Docker Desktop e seu mecanismo em execução:

```powershell
$env:WEB_PORT = "8001"
docker compose up --build -d
```

Abrir **http://localhost:8001**. O nome **http://analisei:8001** é opcional e exige a configuração de hosts descrita no README. Se houver `.env` antigo com porta 8000, atualizar para 8001; a variável do terminal também prevalece.

Diagnóstico:

```sh
docker compose ps -a
docker compose logs --tail=100 web worker scheduler
```

- `docker --version` confirma o cliente; não confirma que o engine esteja funcionando.
- Erro de pipe `docker_engine` significa ausência de conexão com o engine, não falha do aplicativo.
- No Windows foi necessário habilitar Virtual Machine Platform/WSL com privilégios administrativos e reiniciar. Isso já foi resolvido na instalação do usuário; não propor reinstalação a cada falha.
- Porta 8000 ocupada foi resolvida mudando a porta externa para 8001; não encerrar o outro projeto.
- Uma tarefa Celery terminar como sucesso não substitui conferência do estado do arquivo, cobertura e logs de processamento.
- Não executar scripts em janela que fecha imediatamente e concluir que não houve erro; usar um terminal aberto na pasta existente do projeto.

`docker compose down` preserva os volumes. **Não usar `down -v`.** Persistência não equivale a backup; não há fluxo completo automatizado de backup/restore validado.

Para desenvolvimento sem Docker, seguir o README. A API local e o proxy Vite usam 8000 nesse modo; isso é diferente da porta externa 8001 do Compose. Se houver conflito no modo local, ajustar API e proxy juntos. A alternativa local foi testada no ambiente do agente, não como instalação nativa completa no Windows do usuário.

## 8. Validação disponível e como repetir

A evidência da entrega está em [VALIDACAO_V0_2.md](VALIDACAO_V0_2.md): **54 testes backend**, build e formatação frontend, Ruff, dois fluxos de navegador e migrações SQLite. Esses resultados pertencem à entrega de código v0.2, não são uma nova execução por este documento.

A prova real na Anatel conciliou 91 protocolos (90 documentos e um processo relacionado) e recuperou texto/tabela sob demanda. Não foram incorporados conteúdo dos autos, cookies ou links de sessão ao repositório.

Limites: testes de interface usam SQLite/trabalhador local e respostas SEI simuladas; houve teste real do adaptador, não teste completo da instalação Docker do usuário. Foi gerado SQL de migração PostgreSQL, mas não executado um servidor PostgreSQL no ambiente do agente. Não há benchmark de desempenho.

Em `backend/`, com dependências de desenvolvimento instaladas:

```sh
python -m pytest tests -q
python -m ruff check .
python -m ruff format --check .
```

Em `frontend/`:

```sh
npm ci
npm run build
npm run format:check
```

Após compilar o frontend, em `backend/`:

```sh
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python tests/browser_smoke.py
python tests/browser_sei.py
```

Os scripts criam ambientes isolados com dados sintéticos. `BROWSER_EXECUTABLE` permite apontar para Chromium existente. Não executar testes destrutivos no banco do usuário.

### Execução no Windows sem Docker (18/12/2026)

- `iniciar.bat` → `scripts/iniciar.ps1`: instala pelo winget o que faltar (Python 3.12 por usuário, Node.js LTS, Tesseract UB Mannheim; português do `tessdata_fast` quando o instalador não o traz), cria o ambiente em `%LOCALAPPDATA%\AnaliSEI\python`, reinstala dependências e remonta a interface só quando `requirements.txt` ou os arquivos de `frontend/` mudam (hash), roda `alembic upgrade head` e inicia API (127.0.0.1:8001) e `python -m app.worker` com `TASK_MODE=local`. Dados em `%LOCALAPPDATA%\AnaliSEI\dados`. Recusa iniciar se a versão Docker ocupa a porta (`task_mode` do health) e pergunta antes de começar vazio quando há Docker instalado.
- `exportar-dados-do-docker.bat` → `scripts/exportar-dados-docker.ps1` + `scripts/docker_para_sqlite.py`: pausa worker/scheduler, cria o SQLite com as migrações do próprio contêiner, copia todas as tabelas, confere contagens, `foreign_key_check` e `integrity_check`, copia `/data` e confere o número de originais, depois `docker compose stop`. Não altera volumes; pasta de dados existente é renomeada.
- Verificado no ambiente do agente: `docker_para_sqlite.py` contra PostgreSQL local com análise, processo, PDF processado, observação e 450 itens/conteúdos SEI; a API sobre o SQLite gerado listou análises, fontes, PDF original, observações e inventário. `iniciar.ps1` executado em PowerShell 7 no Linux com caminhos simulados (Python, montagem da interface, migração, API e trabalhador processando um PDF; segunda execução sem reinstalar). **Não testado em Windows real** nem com o Docker Desktop do usuário; winget, UAC e Windows PowerShell 5.1 não foram exercitados.

## 9. Pendências além da prioridade atual

Estas são possibilidades de continuidade, não autorização para implementar tudo nesta tarefa:

- Citações e anotações por trecho/versão do teor HTML, sem inventar páginas físicas (a pesquisa no teor já existe).
- Obtenção/importação seletiva de PDFs/anexos pelo conector.
- Relações entre processos, linha do tempo e exportação; correção manual do assunto.
- IA e busca semântica com provedor configurável, recorte de fontes, revisão e citações verificáveis.
- Backup/restore, manutenção de armazenamento e eventual coleta segura de originais órfãos.
- Medições de capacidade, testes reais PostgreSQL e autenticação/autorização antes de uso em rede.

Outros limites: versões salvas e histórico podem crescer fora da cota temporária; não existe análise por IA; a pesquisa no teor alcança só textos já abertos ou salvos; formatos/acessos desconhecidos permanecem desconhecidos; ausência de resultado não prova inexistência documental; participantes homônimos não devem ser unidos automaticamente.

## 10. Histórico útil

| Commit | Entrega |
|---|---|
| [f6e5de2](https://github.com/ericvalter/AnaliSEI/commit/f6e5de260d641f7a903dc7030aae68229d3fb3dc) | Orientação de endereço local e configurador de hosts Windows |
| [e672222](https://github.com/ericvalter/AnaliSEI/commit/e672222032ef31ef75d12aeef40c49d24bd8e79e) | Porta externa padrão 8001 para coexistir com outro projeto |
| [bfe280c](https://github.com/ericvalter/AnaliSEI/commit/bfe280cf780c5638fe3a2ab0e1861a0ba74cf02a) | Tratamento de texto inválido e visibilidade de falhas de processamento |
| [d6fb37d](https://github.com/ericvalter/AnaliSEI/commit/d6fb37d2973d420ff0cca7f1cee52fa56d117bea) | Exclusão de importações PDF e reimportação |
| [cbfcef2](https://github.com/ericvalter/AnaliSEI/commit/cbfcef251ef896736588c2fb31756b3305e90b97) | Diretriz de inventário antes de conteúdos |
| [60d0e7c](https://github.com/ericvalter/AnaliSEI/commit/60d0e7c9e27b63688b17414cec0bee15d6daacdf) | v0.2: inventário Anatel e leitura textual sob demanda |

Ao finalizar a próxima etapa, registrar comportamento entregue, limites, evidências, branch e commit, sem transformar tentativas ou propostas descartadas em funcionalidades concluídas.
