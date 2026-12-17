# AnaliSEI

Aplicativo web para reunir, organizar e analisar vários processos SEI em uma mesma área de trabalho.

O projeto prevê importação de PDFs e coleta por órgão e número de processo. O catálogo permitirá cruzar documentos por assunto, participantes, datas e processos, com acesso às fontes originais.

## Estado do projeto

Fase de arquitetura. Este repositório contém a documentação inicial e o roteiro de implementação. A aplicação ainda não está implementada e não há comandos de instalação ou execução disponíveis.

A coleta automática na instalação SEI da Anatel ainda precisa de validação prática.

## Funcionalidades planejadas

- Áreas de análise que agrupam vários processos.
- Importação de PDFs individuais e consolidados, inclusive em lote.
- Consulta e download de documentos acessíveis pelo número do processo, começando pela Anatel.
- Catálogo de documentos com identificação SEI e filtros combináveis.
- Organização por assuntos, pessoas, organizações e papéis.
- Leitor com referências para arquivo, versão e página de origem.
- Busca textual, linha do tempo e comparação entre processos.
- Análise assistida por IA com fontes verificáveis e revisão humana.
- Controle de cobertura, pendências de leitura e documentos não obtidos.

## Arquitetura proposta

| Camada | Escolha proposta |
|---|---|
| Interface web | React, TypeScript e Vite |
| Leitor de PDF | PDF.js |
| Backend | Python e FastAPI |
| Banco de dados | PostgreSQL |
| Processamento em segundo plano | Celery e Redis |
| Extração e OCR | pdfplumber e Tesseract |
| Busca semântica futura | pgvector |
| Execução local ou em servidor | Docker Compose com contêineres Linux |

As versões e dependências serão fixadas na implementação. A interface será acessada pelo navegador; a primeira instalação pode funcionar localmente.

## Documentação

- [Arquitetura](docs/ARQUITETURA.md): componentes, dados, importações, conectores, interface e critérios de aceite.
- [Roteiro de implementação](docs/ROADMAP.md): etapas e resultados esperados.

## Princípios do projeto

1. Preservar arquivos originais e registrar a origem de cada informação.
2. Distinguir extração automática, classificação sugerida e conclusão do analista.
3. Permitir correção humana sem perder o histórico.
4. Informar a cobertura efetiva do material analisado.
5. Conciliar importação manual e coleta, evitando duplicações indevidas.
6. Manter catalogação, leitura e busca textual utilizáveis sem credenciais de IA.

## Organização prevista do código

Os diretórios abaixo serão adicionados conforme a implementação; atualmente, o repositório possui apenas documentação.

| Diretório previsto | Conteúdo |
|---|---|
| `frontend/` | Interface web e leitor |
| `backend/` | API, módulos de negócio, conectores e tarefas |
| `infra/` | Configuração de execução e implantação |
| `docs/` | Arquitetura e decisões técnicas |
