# AnaliSEI

Aplicativo web para reunir, organizar e analisar vários processos SEI em uma mesma área de trabalho.

## Versão 0.1 — catálogo e leitura

A primeira versão permite criar áreas de análise, cadastrar os processos de um trabalho e importar seus PDFs. A busca consulta documentos de todos os processos selecionados e abre a página física do original que sustenta o resultado.

### Disponível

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
- Controle de revisão para impedir que um salvamento de separação sobrescreva uma edição concorrente.

### Etapas seguintes

A coleta pelo número no SEI da Anatel, classificação por assuntos, identificação de participantes, linha do tempo e consultas por IA ainda não estão implementadas. Cadastrar um número de processo nesta versão organiza os arquivos; não inicia uma consulta ao SEI.

A cobertura se refere aos PDFs recebidos. O aplicativo não presume que um arquivo contenha a íntegra do processo.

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

- [Arquitetura](docs/ARQUITETURA.md)
- [Roteiro de implementação](docs/ROADMAP.md)
- [Validação da versão 0.1](docs/VALIDACAO_V0_1.md)

Os originais permanecem imutáveis. Classificações futuras e conclusões do analista devem manter referências às fontes e distinguir informações extraídas de interpretações.
