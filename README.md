# AnaliSEI

Aplicativo web para reunir, organizar e analisar vários processos SEI em uma mesma área de trabalho.

## Continuidade do desenvolvimento

Agentes devem começar por [AGENTS.md](AGENTS.md) e pelo [guia de continuidade](docs/CONTINUIDADE.md), que registram o estado entregue, as decisões e seus motivos, os limites de validação e o escopo da próxima etapa.

A implementação desta passagem está na branch `feature/catalogo-importacao-pdf`. Em 17/12/2026, a `main` ainda estava em uma etapa anterior. A prioridade seguinte é avaliar a integração **somente da verificação da Anatel**, preservando o restante do fluxo.

## Versão 0.2 — catálogo, inventário SEI e leitura sob demanda

A primeira versão permite criar áreas de análise, cadastrar os processos de um trabalho e importar seus PDFs. A busca consulta documentos de todos os processos selecionados e abre a página física do original que sustenta o resultado.

### Disponível

- Inventário público da Anatel por processo, com histórico, comparação de metadados e indicação de itens restritos ou relacionados.
- Consulta pelo link público da listagem quando a pesquisa por número exigir verificação no navegador; reutilização do link nas atualizações.
- Leitura de texto/HTML sob demanda, com tabelas, referência de origem, data da consulta e hash da representação recebida.
- Cache de texto comprimido, com limite por análise e validade, e salvamento opcional de versões para uso offline.
- Exclusão de importações de PDFs com confirmação, permitindo importar novamente.

- Áreas de análise com nome e objetivo; processos vinculados a uma ou várias áreas.
- Cadastro manual de número SEI/NUP, órgão e objeto do processo.
- Importação de até 20 PDFs por lote, com validação de tamanho, integridade, proteção por senha e número de páginas.
- Preservação dos originais por SHA-256 e reconhecimento de reenvios na mesma análise.
- Extração por página e OCR para páginas digitalizadas, inclusive com rodapé textual sobre uma imagem.
- Progresso persistente, cobertura de leitura e nova tentativa seletiva das páginas não lidas.
- Catálogo com filtros por processo, busca textual e paginação.
- Busca sem acentos; no PostgreSQL, também pesquisa linguística em português.
- Leitor PDF.js com navegação, zoom e abertura do original.
- Separação manual dos documentos de um PDF consolidado, com sugestões conservadoras a partir de rodapés SEI.
- Observações do analista vinculadas ao arquivo e à página, preservadas ao alterar a separação.
- Lista de processos ordenável por número, tempo de duração ou envios entre unidades, a partir dos andamentos públicos lidos do SEI.
- Controle de revisão para impedir que um salvamento de separação sobrescreva uma edição concorrente.

### Etapas seguintes

A tela **Atores e partes** identifica interessados, responsáveis, representantes e unidades, sempre com a fonte. A tela **Assuntos** indica o assunto ou a demanda principal de cada processo, com os trechos que o sustentam. Consultas por IA seguem planejadas. O cadastro de um processo não inicia uma consulta automaticamente: use a tela Inventário SEI. A pesquisa pública por número pode exigir verificação Cloudflare; o aplicativo sinaliza essa condição e aceita o link público da página de listagem obtido pelo usuário no navegador.

A cobertura se refere aos PDFs recebidos. O aplicativo não presume que um arquivo contenha a íntegra do processo.

## Iniciar no Windows sem Docker

Dispensa o Docker Desktop e a máquina virtual do WSL. Dê dois cliques em **iniciar.bat**, na pasta do projeto.

Na primeira vez, o arquivo prepara o que falta, pelo winget do Windows: Python 3.12, Node.js (só para montar a interface) e Tesseract com português para o OCR. Se o Windows pedir permissão, confirme. As próximas vezes só iniciam o AnaliSEI e abrem **http://localhost:8001** no navegador. Deixe a janela preta aberta enquanto usa o aplicativo; fechá-la encerra o AnaliSEI. Se o código for atualizado, o `iniciar.bat` reinstala apenas o que mudou e atualiza o banco preservando os dados.

Os dados ficam em `%LOCALAPPDATA%\AnaliSEI\dados` (banco SQLite `analisei.db` e pasta `originals` com os PDFs). Essa pasta não é apagada por atualizações do projeto.

Diferença em relação ao Docker: a busca continua ignorando acentos, mas não tem a pesquisa linguística em português do PostgreSQL (por exemplo, “contrato” não encontra “contratos”). Sem o Tesseract, PDFs com texto funcionam e páginas digitalizadas ficam como leitura parcial.

### Trazer os dados do Docker

Faça uma vez, antes de usar o `iniciar.bat` (ou depois; uma pasta de dados existente é guardada como `dados-anterior-<data>`, nunca substituída):

1. Abra o Docker Desktop e espere iniciar.
2. Dê dois cliques em **exportar-dados-do-docker.bat**.

O script copia o banco PostgreSQL para SQLite e os PDFs originais para `%LOCALAPPDATA%\AnaliSEI\dados`, confere a quantidade de registros de cada tabela e de PDFs e, no fim, para os contêineres. Os volumes do Docker não são alterados: para voltar, use `docker compose up -d`. Depois de conferir suas análises no `iniciar.bat`, feche o Docker Desktop e desative a opção de iniciá-lo com o Windows. Só desinstale o Docker quando tiver certeza de que não precisa mais dos dados dele.

## Iniciar com Docker Desktop

Pré-requisito: Docker Desktop com Docker Compose e contêineres Linux. No Windows, use o mecanismo WSL 2 do Docker Desktop.

Na pasta do projeto:

```sh
docker compose up --build -d
```

Para usar **http://analisei:8001**, faça a configuração única do Windows descrita abaixo. O acesso por **http://localhost:8001** também está disponível. Crie uma área de análise, cadastre os processos e importe os PDFs. O catálogo inicia vazio; não há documentos demonstrativos misturados aos seus arquivos.

A primeira execução baixa as imagens, instala as dependências e cria o banco. Para acompanhar:

```sh
docker compose logs -f web worker scheduler
```

Para parar preservando os dados:

```sh
docker compose down
```

Banco, originais e estado do Redis ficam em volumes persistentes. Não utilize `docker compose down -v` se quiser manter esses dados.

A configuração padrão expõe somente a interface em `127.0.0.1:8001`. Banco e Redis não publicam portas. O piloto é individual e ainda não possui login; a publicação em rede depende da etapa de autenticação e autorização prevista na arquitetura.

A porta padrão do Docker é **8001**, para permitir que outro projeto continue usando a porta 8000. Se já existir um arquivo `.env` de uma instalação anterior, altere `WEB_PORT=8000` para `WEB_PORT=8001` e execute `docker compose up -d`. Uma variável `WEB_PORT` definida no terminal também prevalece sobre o padrão. A porta interna do contêiner permanece 8000.

Ajustes opcionais: copie `.env.example` para `.env`, altere os valores e execute novamente o Compose. Os limites apresentados na interface correspondem à configuração padrão de 50 MB e 1.000 páginas por PDF. Não há chaves de IA necessárias nesta versão.

### Usar o endereço http://analisei:8001 no Windows

O nome `analisei` precisa apontar para `127.0.0.1` no computador onde o Docker está em execução. A configuração é feita uma vez no Windows, por meio do arquivo `hosts`.

Abra o **PowerShell como administrador**, entre na pasta do projeto e execute:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\configurar-endereco.ps1
```

O comando executa apenas o configurador fornecido neste repositório; a opção de execução vale para esse processo do PowerShell. O script faz backup, preserva as outras entradas, evita duplicação e interrompe a operação se `analisei` já apontar para outro endereço.

Com o Docker Desktop aberto, inicie a aplicação normalmente:

```sh
docker compose up --build -d
```

Depois, abra **http://analisei:8001**. O configurador não inicia o Docker nem instala a aplicação. A associação é local ao computador configurado.

Como alternativa manual, acrescente `127.0.0.1 analisei` a `C:\Windows\System32\drivers\etc\hosts`, usando um editor aberto como administrador. Para desfazer, remova somente a entrada `analisei` criada pelo configurador e execute `ipconfig /flushdns`.

## Consultar o inventário SEI

1. Cadastre os processos na sua área de análise, com órgão **Anatel**.
2. Abra **Inventário SEI**, selecione um processo ou um lote de até 20 e clique em **Consultar SEI**.
3. Se aparecer **Verificação necessária**, o AnaliSEI lista os processos que aguardam verificação. Use **Abrir pesquisa e copiar número** (ou selecione o processo e use **Abrir pesquisa pública**): o número é copiado para a área de transferência. No site da Anatel, cole o número, conclua a verificação e abra o resultado do processo. A cópia automática do número só funciona em http://localhost:8001; pelo nome `analisei` o aplicativo mostra o número para cópia manual.
4. Copie o endereço da página **Pesquisa Processual**, que contém a lista dos documentos. No AnaliSEI, use **Informar link** no processo pendente (ou selecione o processo) e cole o endereço em **Link público da listagem**. Ao colar um link de listagem da Anatel, a consulta começa sozinha; também é possível digitar o link e usar **Consultar SEI**.
**Vários processos de uma vez:** em **Carregar vários processos de uma vez**, cole os números dos processos (ou deixe em branco para usar os processos da Anatel da análise) e clique em **Copiar pesquisa e abrir Anatel**. O AnaliSEI monta a pesquisa “A ou B ou C”, copia e abre a pesquisa pública; números novos são cadastrados na análise. Na Anatel, cole no campo Pesquisa livre, conclua a verificação e clique em Pesquisar: o AnaliSEI não envia a pesquisa. Na página de resultados, selecione tudo (Ctrl+A), copie e cole em **Carregar vários processos de uma vez**. O AnaliSEI lê os links de listagem dos processos desta análise que aparecem ali, consulta todos e ignora os demais. Com mais de uma página de resultados, cole cada página. Copie direto do navegador: colar em um editor de texto antes remove os links.

5. As atualizações seguintes reutilizam o último link público válido. Caso a origem expire ou invalide o link, obtenha um novo pela consulta pública.

A consulta registra somente metadados: número SEI, tipo/descrição, datas, unidade, acesso observado e link, quando disponíveis. Documentos restritos e processos relacionados permanecem no inventário; um processo relacionado não é incorporado automaticamente à análise. Diferenças de contagem geram **Listagem parcial**, sem presumir que os itens anteriores desapareceram.

Use **Ler texto** para obter somente o documento escolhido. O leitor exibe texto e tabelas sem gerar PDF, remove conteúdo ativo do HTML e informa a data e a referência da consulta. Documentos externos em PDF ou outro formato são abertos pela opção **Abrir no SEI**; o aplicativo não baixa esses arquivos automaticamente.

O texto consultado é comprimido em cache por até 24 horas. O limite padrão é de 25 MB de cache por análise; as entradas temporárias mais antigas podem ser removidas para respeitá-lo. **Salvar texto offline** preserva a versão escolhida, sua origem, data e hash. **Limpar cache** preserva o inventário, os PDFs importados e todas as versões explicitamente salvas; estas não entram na cota temporária.

A busca do inventário consulta apenas metadados. A busca nos PDFs continua na tela **Documentos**. Busca no teor dos textos HTML e consultas por IA ainda não estão disponíveis. Quando uma segmentação de PDF informar o mesmo número SEI e estiver vinculada ao mesmo processo, o inventário oferece **Abrir no PDF importado**.

Configurações opcionais em `.env`: `SEI_CACHE_MB=25` (entre 1 e 500 MB) e `SEI_CACHE_HOURS=24` (entre 1 e 168 horas). Execute novamente o Compose para aplicar.

## Desenvolvimento sem Docker

Pré-requisitos: Python 3.12+, Node.js 24 e, para OCR, Tesseract com o idioma português. PDFs textuais podem ser lidos sem Tesseract; páginas cujo OCR falhar são explicitamente registradas como leitura parcial.

Em `backend/`, crie e ative um ambiente virtual Python e instale:

```sh
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
```

Sem `DATABASE_URL`, o ambiente de desenvolvimento utiliza SQLite em `backend/data/analisei.db`. Esse modo serve ao piloto local e aos testes; o Compose utiliza PostgreSQL. `TASK_MODE=local` usa o trabalhador persistente descrito abaixo, sem Redis.

Configure `TASK_MODE=local` em dois terminais. No PowerShell:

```powershell
$env:TASK_MODE = 'local'
```

No Bash:

```sh
export TASK_MODE=local
```

No primeiro terminal, dentro de `backend/` e com o ambiente virtual ativo:

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

No segundo terminal, também em `backend/`:

```sh
python -m app.worker
```

Em um terceiro terminal, dentro de `frontend/`:

```sh
npm ci
npm run dev
```

Abra **http://localhost:5173**. O Vite encaminha `/api` para o backend. O modo local continua processando a fila mesmo depois de fechar o navegador; os dois processos Python devem permanecer em execução.

Para servir a interface compilada pela API, execute `npm run build` e configure `WEB_DIR` com o caminho absoluto de `frontend/dist` antes de iniciar a API.

## Verificações

Evidências e limites desta etapa: [Validação da versão 0.2](docs/VALIDACAO_V0_2.md).

Em `backend/`:

```sh
python -m pytest tests -q
```

Em `frontend/`:

```sh
npm run build
```

Teste opcional do fluxo completo no Chromium, após compilar o frontend e com o ambiente Python ativo em `backend/`:

```sh
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python tests/browser_smoke.py
```

Esse teste cria um banco temporário e um PDF sintético, inicia API e trabalhador, usa a interface e verifica recarga e tela móvel. Não usa processos reais. Se houver um Chromium disponível, `BROWSER_EXECUTABLE` permite informar seu caminho. `TEST_SCREENSHOT_DIR` habilita capturas em um diretório local escolhido.

Detalhes dos resultados e das limitações de validação: [Validação da versão 0.1](docs/VALIDACAO_V0_1.md).

## Estrutura

| Diretório | Conteúdo |
|---|---|
| `frontend/` | React, TypeScript, leitor PDF.js, estilos e fontes locais |
| `backend/app/` | API FastAPI, modelos, extração/OCR e trabalhadores |
| `backend/migrations/` | Evolução do esquema com Alembic |
| `backend/tests/` | Testes de integração e fluxo no navegador |
| `infra/` | Imagem de execução com Tesseract em português |
| `docs/` | Arquitetura, roteiro e evidências de validação |

No Compose, a API e os trabalhadores compartilham o mesmo código e o armazenamento dos originais. Celery/Redis distribuem o trabalho; tarefas pendentes são reconciliadas periodicamente a partir do banco.

## Documentação

- [Diretrizes para agentes](AGENTS.md)
- [Continuidade e decisões do projeto](docs/CONTINUIDADE.md)
- [Validação da versão 0.2](docs/VALIDACAO_V0_2.md)
- [Arquitetura](docs/ARQUITETURA.md)
- [Roteiro de implementação](docs/ROADMAP.md)
- [Validação da versão 0.1](docs/VALIDACAO_V0_1.md)

Os originais permanecem imutáveis. Classificações futuras e conclusões do analista devem manter referências às fontes e distinguir informações extraídas de interpretações.
