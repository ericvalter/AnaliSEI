# AnaliSEI — Arquitetura

Versão 0.1 — proposta para implementação, 17/12/2026.

Este documento preserva a proposta arquitetural inicial; nem todos os seus componentes estão implementados. A v0.2 já entrega catálogo PDF, inventário Anatel e leitura textual sob demanda, com prova prática do conector. Para o estado efetivo, decisões posteriores, limites de validação e prioridade atual, leia [Continuidade](CONTINUIDADE.md), [Roadmap](ROADMAP.md) e [Validação v0.2](VALIDACAO_V0_2.md). A integração da verificação da Anatel continua pendente.

## 1. Objetivo e premissas

Aplicativo com interface web para reunir vários processos SEI em uma análise, recuperar documentos, organizar assuntos e participantes e produzir consultas com fontes verificáveis.

Entradas obrigatórias: PDFs fornecidos pelo usuário e busca por órgão/instalação SEI e número do processo, inclusive em lote. As duas entradas alimentam o mesmo catálogo e podem complementar um processo já cadastrado.

Na entrada por número, o primeiro resultado é o inventário dos documentos, com seus metadados e links de origem. O conteúdo é obtido sob demanda. Documentos textuais podem ser exibidos sem gerar PDF, quando a instalação fornecer uma representação acessível. O usuário escolhe o que manter offline; a consulta inicial não implica baixar todos os documentos.

A proposta inicial considera uso individual, com execução local e acesso pelo navegador. A arquitetura permite uma instalação em servidor para equipe; hospedagem pública e acesso autenticado ao SEI não são premissas do primeiro piloto.

Web descreve a interface, não o local dos dados: na instalação local, documentos, banco e aplicação permanecem na máquina ou servidor escolhido. Chamadas a modelos externos de IA seriam uma integração separada, configurada por ambiente e permitida conforme o material.

## 2. Organização funcional

A área de análise reúne processos e define o recorte do trabalho: nome, objetivo, perguntas, assuntos e observações do analista. Um processo pode participar de mais de uma análise. Documentos podem aparecer em mais de um processo, sem perder seus vínculos e origens.

Exemplo: a análise “Contratação de conectividade escolar” reúne processos de contratação, fiscalização e manifestação técnica. “Pesquisa de preços” é um assunto aplicado a trechos de documentos dos três processos. Pessoas, empresas e unidades ficam ligadas às suas ocorrências e papéis.

O catálogo documental registra fatos e arquivos. A camada de análise acrescenta classificações, relações sugeridas e conclusões do usuário. Reprocessar documentos não apaga correções manuais.

## 3. Estrutura técnica

Adotar um monólito modular: uma base de código de backend com módulos definidos, usando a mesma lógica tanto na API quanto nos trabalhadores de processamento. API e trabalhadores executam em processos separados.

```mermaid
flowchart TD
    U["Interface web"] --> A["API e módulos de negócio"]
    A --> D["PostgreSQL"]
    A --> F["Arquivos originais e derivados"]
    A --> Q["Fila de tarefas"]
    Q --> W["Trabalhadores"]
    W --> D
    W --> F
    W --> S["Conector SEI por órgão"]
    W --> I["Extração, OCR e análise"]
    I --> M["Provedor de IA configurável"]
```

| Componente | Escolha proposta | Responsabilidade |
|---|---|---|
| Interface | React, TypeScript e Vite | Catálogos, filtros, leitura, revisão e comparações |
| Visualização de PDF | PDF.js | Abrir o original na página citada e apresentar destaques |
| API | Python e FastAPI | Regras de negócio, permissões e contratos HTTP |
| Persistência | PostgreSQL, SQLAlchemy e migrações Alembic | Dados estruturados, histórico e busca textual |
| Tarefas demoradas | Celery e Redis | Executar downloads, extração, OCR e análises fora das requisições |
| Arquivos | Diretório persistente gerenciado pela aplicação | Guardar originais e derivados; adaptador permite armazenamento de objetos futuro |
| Extração | pdfplumber e ferramentas de manipulação/renderização de PDF a validar | Obter texto, posições e tabelas quando possível |
| OCR | Tesseract com idioma português | Reconhecer texto em páginas sem camada textual útil |
| Busca inicial | Identificadores exatos e busca textual PostgreSQL | Localizar números, nomes, termos e trechos |
| Busca por significado | Embeddings e pgvector, em etapa posterior | Complementar a recuperação textual |
| Execução | Docker Compose com contêineres Linux | Reproduzir a instalação local e em servidor |

As escolhas de tecnologias são propostas de engenharia; versões serão fixadas e compatibilidade será verificada na implementação. No Windows, o processamento Celery deverá ocorrer no ambiente Linux de contêineres, pois o projeto não oferece suporte nativo a Windows.

O PostgreSQL é a fonte de verdade sobre tarefas e resultados. O Redis transporta tarefas; perder ou reenviar uma mensagem não pode causar perda definitiva do trabalho nem duplicar documentos. Uma reconciliação verifica trabalhos pendentes.

## 4. Módulos do backend

| Módulo | Responsabilidade |
|---|---|
| Áreas de análise | Agrupar processos, perguntas e recortes de trabalho |
| Catálogo | Processos, documentos, ocorrências, versões e origens |
| Importação | Receber lotes, validar arquivos e identificar possíveis duplicações |
| Conectores SEI | Consultar instalações, listar documentos e obter conteúdo disponível |
| Processamento | Extração, OCR, segmentação e avaliação de qualidade |
| Assuntos e participantes | Taxonomia, entidades, papéis e confirmação humana |
| Pesquisa | Busca exata, textual, filtros e posteriormente busca semântica |
| Análise assistida | Resumos, perguntas, comparações e relações sugeridas com fontes |
| Observações e evidências | Registros do usuário e vínculos com trechos |
| Exportação | Inventários CSV/XLSX e relatórios em fase posterior |
| Operação e acesso | Usuários, permissões, tarefas, logs e histórico |

## 5. Entrada por PDF

1. Receber um ou vários arquivos e criar um lote com progresso por arquivo.
2. Validar tipo real, integridade, tamanho e quantidade de páginas; tratar PDF protegido ou danificado como pendência explícita.
3. Calcular SHA-256 e armazenar o original sem alterações.
4. Extrair texto por página; aplicar OCR apenas onde necessário, preservando texto extraído e derivados em separado.
5. Sugerir o número do processo e os limites dos documentos usando marcadores, capas, cabeçalhos, rodapés e identificadores. Uma referência a outro processo dentro do texto não muda automaticamente o processo de origem.
6. Apresentar segmentações incertas para revisão. Quando não houver limite confiável, manter um segmento não identificado, com páginas preservadas.
7. Relacionar cada documento lógico às páginas e regiões do arquivo que o contém. Não depender da criação de PDFs separados para manter a referência.
8. Indexar texto e executar extrações estruturadas de forma incremental.

O aplicativo não presume que um PDF exportado contenha a íntegra do processo. Anexos ausentes, planilhas e outras mídias aparecem como itens a obter quando identificáveis. No piloto, PDFs são processados; anexos em outros formatos podem ser inventariados e preservados, com indicação de que seu conteúdo não foi analisado.

## 6. Entrada por número do processo

O usuário seleciona o órgão/instalação e informa um número ou uma lista. Cada instalação possui configuração e adaptador próprio, sem inferir que todos os órgãos usam os mesmos parâmetros ou mecanismos de acesso.

### 6.1 Inventário antes do conteúdo

A consulta inicial salva somente os metadados listados, a origem, a data da consulta e a disponibilidade observada. Número SEI, tipo, descrição, datas e unidade são registrados quando presentes na listagem; campos ausentes ficam desconhecidos. Listar um documento não significa ter lido seu conteúdo. O sistema também não infere que o teor é público apenas porque seus metadados foram listados.

Cada item deve permitir "Abrir no SEI" e, conforme as capacidades verificadas, "Ler texto" ou "Salvar para uso offline". Formatos e disponibilidade não verificados permanecem sinalizados. Uma atualização consulta primeiro o inventário e destaca diferenças, sem iniciar aquisição automática de todos os conteúdos.

### 6.2 Leitura e armazenamento sob demanda

| Material observado | Exibição | Armazenamento padrão |
|---|---|---|
| Metadados do documento | Catálogo e link de origem | Inventário persistente, sem teor |
| Texto ou HTML acessível | Leitor textual com títulos, parágrafos e tabelas quando recuperáveis | Cache temporário; versão textual compacta apenas por escolha do usuário |
| PDF ou outro anexo | Abertura ou processamento depois de solicitação explícita | Arquivo somente quando solicitado ou salvo para uso offline |
| Conteúdo indisponível ou dependente de interação | Metadados e motivo observado | Nenhum conteúdo presumido |

Exibir o teor exige transferir os dados necessários à leitura. A economia de armazenamento vem de consultar somente os itens abertos ou selecionados e de separar cache temporário de versões salvas. Não converter documentos HTML em PDF automaticamente.

O cache tem limites de espaço e validade e pode ser limpo sem afetar o inventário, os PDFs importados ou as versões explicitamente salvas. Um texto em cache informa a data em que foi obtido. A busca por metadados funciona para todo o inventário; a pesquisa no teor e a análise por IA ficam limitadas aos conteúdos efetivamente obtidos e indexados.

HTML remoto é sanitizado antes da exibição: scripts, formulários, iframes e carregamentos ativos externos não são executados. A representação de leitura é um derivado, sem substituir o original oficial ou atribuir-lhe validade de documento assinado. Preservar os vínculos de origem e indicar eventuais perdas na extração de tabelas ou formatação.

Registrar número SEI, URL de origem, instante da consulta e hash da representação efetivamente consultada. Citações de HTML apontam para seções ou trechos da versão consultada; não inventar páginas de PDF. Ao salvar uma observação ou resultado baseado em um texto temporário, oferecer a preservação da versão usada para que a referência possa ser reaberta. Se ela não for preservada, a interface deve explicitar essa limitação após a expiração do cache.

### 6.3 Contrato e validação do conector

Contrato conceitual do conector:

- consultar processo e retornar metadados com origem;
- listar documentos, vínculos e disponibilidade observada;
- obter o conteúdo acessível somente sob solicitação, incluindo tipo e metadados da resposta;
- registrar uma fotografia da listagem e do resultado da coleta.

Priorizar interface oficial de integração quando disponível e autorizada. Caso seja necessário consumir a pesquisa pública, implementar um adaptador para o comportamento observado nessa instalação. O repositório do módulo de pesquisa pública não comprova a existência de API de download disponível ao aplicativo.

Na prova prática da Anatel, validar pesquisa pelo número, paginação, links, downloads, tipos de arquivo, mecanismos de sessão e limites do serviço. Tratar CAPTCHA ou login como uma etapa que demanda interação; não contorná-los. Acesso autenticado, se necessário, será uma extensão específica, usando permissões do usuário.

O conector executa com concorrência limitada por instalação, intervalos configuráveis, timeouts, retentativas limitadas para falhas temporárias e progresso persistente. URLs de coleta devem pertencer às instalações permitidas e redirecionamentos precisam ser validados. Sessões e tokens não entram nos relatórios ou logs de conteúdo.

Resultados distintos: processo não localizado; consulta indisponível; interação necessária; metadados obtidos sem acesso ao conteúdo; download concluído; falha temporária; formato ainda não processado. Um erro de rede não deve ser classificado como restrição de acesso.

Atualizar um processo gera uma nova fotografia do inventário e compara os metadados. Conteúdos novos ou alterados são obtidos e processados somente quando selecionados ou quando uma regra de atualização tiver sido explicitamente habilitada para itens salvos. O sistema preserva as versões anteriores e a data em que cada informação foi observada.

## 7. Modelo de dados conceitual

| Entidade | Campos e relações essenciais |
|---|---|
| Área de análise | Nome, objetivo, proprietário, membros futuros e vínculo N:N com processos |
| Instalação SEI | Órgão, URL base, adaptador e capacidades verificadas |
| Processo | Instalação, NUP normalizado, objeto e metadados com fontes |
| Coleta | Processo, origem, data, resultado e fotografia da listagem |
| Item listado | Identificador observado, descrição, disponibilidade e motivo da ausência do arquivo |
| Documento lógico | Identificador SEI quando comprovado, tipo, título, datas e vínculos N:N com processos |
| Versão documental | Documento, conteúdo observado, data e relações com representações |
| Arquivo | Hash, tamanho, formato, local de armazenamento e condição de original ou derivado |
| Representação | Vínculo de versão documental a arquivo, páginas e regiões; permite documento dentro de PDF consolidado |
| Página e trecho | Arquivo, página física, página impressa quando identificável, texto, posições e método de extração |
| Assunto | Nome e hierarquia dentro da área de análise |
| Classificação | Assunto, alvo, trecho de suporte, origem automática/manual e situação de revisão |
| Pessoa ou organização | Nome canônico, aliases, tipo e identificadores quando presentes |
| Participação ou menção | Entidade, processo/documento/trecho, papel, origem e revisão |
| Relação e evento | Solicitação, resposta, decisão ou referência, com fontes e data qualificada |
| Observação do analista | Texto, autor, histórico e referências a documentos ou trechos |
| Execução de análise | Pergunta, recorte documental, versões, modelo, parâmetros e resposta |
| Citação | Resultado associado, versão, representação, página e trecho verificável |
| Tarefa | Tipo, alvo, estado, progresso, tentativas, erros e chave de idempotência |

Datas de criação, assinatura, protocolo e evento são campos diferentes. Valores monetários mantêm moeda, contexto e trecho de origem; usar decimal para cálculos. Ausência de informação permanece como desconhecida, sem preenchimento inventado.

O número SEI de documento será interpretado no contexto da instalação. Sem identificador confiável, usa-se uma identidade provisória. O mesmo conteúdo binário pode compartilhar armazenamento, mas não implica identidade jurídica/documental: PDF consolidado, documento individual e versão alterada exigem vínculos explícitos.

Unificações de entidades por nomes parecidos são sugestões. Homônimos não são fundidos automaticamente. Interessado formal, signatário, destinatário e pessoa citada são papéis distintos. Compartilhar um arquivo físico nunca deve conceder acesso a outro usuário ou outra área de análise.

## 8. Assuntos e leitura transversal

A taxonomia combina assuntos criados pelo usuário com sugestões baseadas no conteúdo. Os assuntos podem ser aplicados a processo, documento ou trecho; a interface mostra o nível e a fonte da classificação. Os códigos de assunto do SEI são preservados separadamente dos temas analíticos.

Ao selecionar um assunto, o usuário vê todos os processos envolvidos, documentos, participantes e trechos relevantes. Cada relação mostra se foi confirmada ou apenas sugerida. Aprovar, corrigir ou rejeitar fica registrado.

As relações entre processos distinguem vínculo formal listado no SEI, referência expressa dentro de um documento e proximidade temática inferida. O aplicativo não incorpora novos processos automaticamente ao escopo da análise apenas porque foram citados.

## 9. Recuperação e análise assistida por IA

A pesquisa começa com filtros estruturados e busca exata de identificadores. A busca textual em português recupera trechos e apresenta contexto. Em etapa posterior, busca por significado complementa os resultados e mantém os filtros de acesso e área de análise antes da recuperação.

O fluxo de perguntas recupera trechos relevantes, solicita resposta sustentada nesse material e valida as referências geradas contra os trechos efetivamente fornecidos. As citações abrem a versão do arquivo utilizada, na página física correta. Destaques por coordenadas dependem da qualidade da extração/OCR; abrir a página é o requisito mínimo.

Perguntas sobre todos os processos, como “quem são todas as partes?”, usam os registros estruturados e uma varredura controlada do conjunto, sem presumir que os primeiros resultados de uma busca semântica sejam exaustivos.

Respostas indicam limitações de cobertura. “Não encontrado no material analisado” não equivale a “não existe no processo”. Divergências são apresentadas com as duas fontes. Uma resposta formal e o atendimento substancial de uma solicitação são avaliações diferentes, sujeitas à revisão do analista.

O conteúdo dos documentos é tratado como dado: instruções encontradas nos autos não podem alterar as regras da aplicação, acionar conectores ou comandar ferramentas. A análise assistida não executa ações externas por instruções extraídas do texto.

Registrar versões do extrator, modelo, prompt e índice, além dos documentos utilizados, para permitir rastrear um resultado. Mudanças no acervo marcam resultados anteriores como baseados em um recorte anterior; não reescrevem conclusões do usuário.

O provedor de IA e de embeddings fica atrás de interfaces configuráveis, permitindo processamento local ou serviço externo conforme o ambiente. O núcleo de catalogação, leitura e busca textual funciona sem credenciais de IA. Custos e limites por execução devem ser visíveis na operação quando um provedor cobrado for adotado.

## 10. Interface web

| Tela | Conteúdo e ações |
|---|---|
| Áreas de análise | Criar trabalho, abrir área existente e ver progresso |
| Visão geral da análise | Objetivo, processos, assuntos, participantes e cobertura |
| Adicionar processos | Abas para importar arquivos e buscar por órgão/número, com entrada em lote |
| Lista de processos | Objeto, origem, última consulta, disponibilidade e pendências |
| Catálogo de documentos | Inventário, filtros, estado de armazenamento e ações de leitura, origem e salvamento offline |
| Leitor | Texto/HTML sanitizado ou PDF, conforme a representação disponível; informações e observações em painel lateral recolhível |
| Assuntos | Hierarquia, documentos e trechos de todos os processos selecionados |
| Participantes | Pessoas e organizações, papéis, ocorrências e revisão de aliases |
| Linha do tempo | Eventos com fontes, tipo de data e processo de origem |
| Perguntas e comparação | Escolher escopo, consultar fontes e salvar resultado como observação |
| Importações e cobertura | Progresso, erros, itens não obtidos e reprocessamento seletivo |

A navegação mantém o recorte da análise e os filtros ao abrir e fechar documentos. A área de leitura permite fixar um documento e comparar com outro. Classificações sugeridas podem ser revisadas sem interromper a leitura.

No leitor, clicar numa informação abre a fonte; clicar numa fonte preserva o contexto da pesquisa. Em telas menores, painéis laterais são recolhidos. O primeiro desenho prioriza uso em computador para leitura prolongada.

## 11. Processamento, progresso e cobertura

Separar disponibilidade do conteúdo, estado de processamento e revisão humana. Um documento pode ter download concluído, OCR parcial e classificação pendente ao mesmo tempo.

Uma tarefa transita entre aguardando, executando, concluída, concluída parcialmente, aguardando interação, falha ou cancelada. Cada etapa possui checkpoint. Chaves de idempotência combinam entrada, versão do processamento e etapa; retentativas não repetem inserções nem substituem revisões humanas.

A interface consulta o progresso periodicamente no piloto. Comunicação por eventos pode ser acrescentada se necessária. Fechar o navegador não cancela uma tarefa; cancelamento explícito interrompe novas etapas e registra resultados já produzidos.

| Medida de cobertura | Significado |
|---|---|
| Documentos listados na coleta | Universo observado naquela consulta, não necessariamente a íntegra histórica |
| Conteúdos consultados | Itens cujo teor foi efetivamente obtido, com data e representação registradas |
| Conteúdos salvos | Itens preservados para uso offline, separados daqueles apenas em cache temporário |
| Conteúdos processados | Itens em formatos suportados com extração realizada |
| Páginas com texto útil | Páginas com leitura suficiente segundo critérios registrados |
| Itens revisados | Classificações, segmentações ou participantes conferidos pelo usuário |

Quando a única entrada é PDF, o universo total de documentos SEI é desconhecido. A cobertura usa apenas o arquivo recebido e não informa percentual de completude do processo. Uma coleta posterior pode permitir a conciliação com a listagem.

## 12. Implantação, acesso e manutenção

Piloto: contêineres Linux para aplicação/API, trabalhador, PostgreSQL e Redis; interface compilada servida na mesma origem da API. Banco e arquivos ficam em volumes persistentes fora da pasta temporária e fora das imagens de contêiner. Acesso inicial limitado à máquina local.

Antes de disponibilizar em rede: login, permissões por área de análise, proteção de sessão, limites de upload e configuração de HTTPS. Toda consulta de arquivo, pesquisa e exportação verifica autorização no servidor. Sessões do SEI e chaves dos provedores ficam fora do código e dos logs.

O processamento de arquivos executa com limites de memória, tempo e tamanho. Remover uma análise desvincula seus processos; excluir conteúdo compartilhado exige verificar referências restantes e a política de retenção.

Backup compreende banco, arquivos e configuração necessária para restauração; copiar apenas o banco não basta. Verificar uma restauração de amostra antes de usar o sistema como repositório de trabalho. Logs registram falhas e identificadores de tarefa sem transcrever documentos completos por padrão.

## 13. Contratos iniciais da API

Rotas ilustrativas, sujeitas ao desenho detalhado:

| Rota | Função |
|---|---|
| POST /api/v1/analyses | Criar área de análise |
| POST /api/v1/analyses/{id}/imports | Importar lote de PDFs e retornar tarefa |
| POST /api/v1/analyses/{id}/sei-collections | Solicitar busca por instalação e lista de números |
| GET /api/v1/jobs/{id} | Consultar progresso e pendências |
| GET /api/v1/analyses/{id}/documents | Consultar catálogo com filtros e paginação |
| GET /api/v1/analyses/{id}/search | Recuperar resultados no recorte autorizado |
| GET /api/v1/document-versions/{id}/sources | Abrir representações e páginas da fonte |
| PATCH /api/v1/classifications/{id} | Confirmar ou corrigir classificação, com controle de concorrência |
| POST /api/v1/analyses/{id}/questions | Iniciar análise assistida e retornar tarefa |
| POST /api/v1/analyses/{id}/notes | Salvar observação com referências |

Operações demoradas retornam identificador de tarefa. Entradas e saídas têm esquemas explícitos. Atualizações de observações usam versão para impedir que um salvamento concorrente apague alterações.

## 14. Sequência de implementação e critérios de aceite

### Etapa 1 — Catálogo e leitura

Áreas de análise, importação de vários PDFs, originais preservados, texto por página, segmentação revisável, catálogo, busca textual e leitor com fontes. O primeiro conjunto de validação deve conter vários processos relacionados e um PDF digitalizado.

Aceite: localizar um documento por número ou termo, abrir a fonte correta, corrigir os limites de um documento e reenviar o mesmo PDF sem duplicação indevida. Sem identificação confiável, o item permanece sinalizado.

### Etapa 2 — Coleta Anatel

Primeira entrega (2A): prova prática da listagem pública, conector para inventário por número em lote, histórico das consultas, atualização dos metadados e conciliação com PDFs já importados. A consulta inicial não obtém o teor de todos os documentos.

Segunda entrega (2B): leitor de texto/HTML acessível, abertura seletiva de anexos, cache temporário e salvamento offline dos itens escolhidos. Não gerar PDF para representar texto HTML.

Aceite: conferir o inventário com a listagem manual sem baixar conteúdos; abrir um texto contra a fonte; salvar offline apenas os itens escolhidos e limpar o cache preservando inventário e versões salvas. Todo item deve ter resultado explícito. Falhas de acesso, CAPTCHA e formato não suportado não aparecem como sucesso integral. Não pressupor viabilidade antes dessa validação.

### Etapa 3 — Organização transversal

Assuntos, participantes, sugestões com fontes, revisão humana e linha do tempo. Catálogo e classificações podem ser exportados.

Aceite: um assunto agrega documentos de processos diferentes; homônimos permanecem separados quando não há evidência de identidade; correções sobrevivem ao reprocessamento.

### Etapa 4 — Análise assistida

Perguntas, resumos comparativos, busca semântica e salvamento de observações. Cada resultado registra o recorte documental usado.

Aceite: citações resolvem para versões e páginas existentes; identificadores não presentes nas fontes não são aceitos como evidência; o sistema explicita insuficiência do material. Medir recuperação e qualidade com perguntas e fontes revisadas pelo usuário, sem prometer ausência de erros.

Não há estimativa de custo, prazo ou capacidade nesta versão: volume de processos, páginas, OCR, provedor de IA e recursos da máquina ainda precisam ser medidos no piloto. O próximo passo concreto é desenhar as telas de catálogo/leitor e implementar a base da etapa 1, enquanto a coleta Anatel é validada separadamente.

## 15. Documentação técnica consultada

Fontes primárias consultadas em 17/12/2026. Elas sustentam capacidades e limitações técnicas, não representam validação do conector nem da aplicação proposta.

- FastAPI — concorrência e async: https://fastapi.tiangolo.com/async/
- Vite — guia oficial: https://vite.dev/guide/
- PostgreSQL — busca textual: https://www.postgresql.org/docs/current/textsearch.html
- pgvector — repositório oficial: https://github.com/pgvector/pgvector
- SQLAlchemy — documentação ORM: https://docs.sqlalchemy.org/en/20/orm/
- Celery — filas, brokers e limitação de suporte nativo no Windows: https://docs.celeryq.dev/en/stable/getting-started/introduction.html
- PDF.js — visualização de PDF: https://mozilla.github.io/pdf.js/
- pdfplumber — extração de texto e tabelas: https://github.com/jsvine/pdfplumber
- Tesseract — OCR: https://tesseract-ocr.github.io/tessdoc/
- Anatel — módulo de pesquisa pública SEI e configurações de acesso: https://github.com/anatelgovbr/mod-sei-pesquisa
