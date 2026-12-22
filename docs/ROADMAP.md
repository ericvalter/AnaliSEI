# AnaliSEI — Roteiro de implementação

Este roteiro deriva da [arquitetura inicial](ARQUITETURA.md). A etapa 1 e parte da etapa 2 estão implementadas na v0.2. O detalhamento está em [Validação da versão 0.2](VALIDACAO_V0_2.md) e no [guia de continuidade](CONTINUIDADE.md). As etapas 3 e 4 seguem planejadas.

## Prioridade atual — verificação da Anatel

Avaliar a viabilidade de incorporar a verificação da consulta pública ao aplicativo. Ainda não foi implementada. O usuário limitou expressamente a automação à verificação: **“a unica automatizaçao qu quero é a da verificação o resto deixa ocmo esta”**.

Preservar o caminho funcional pelo link da listagem e o restante do fluxo. Não introduzir extensão de navegador nem ampliar essa etapa para automatizar pesquisa, navegação, coleta ou downloads no navegador. A página observada restringe incorporação por iframe e uma janela comum não compartilha sessão automaticamente com o backend; começar pela prova técnica descrita no guia.

- [x] Avaliar viabilidade: a verificação é conferida no servidor da Anatel e resulta em um link de listagem assinado; o aplicativo não a conclui por conta própria (ver guia de continuidade).
- [x] Simplificar a passagem do link: cópia do número ao abrir a pesquisa, consulta ao colar link válido e quadro de processos aguardando verificação.
- [x] Carga em lote colando a página de resultados da pesquisa pública: uma verificação por pesquisa, links assinados de cada processo.
- [ ] Confirmar com uso real na Anatel: pesquisa com vários números, cópia dos resultados com links e validade dos links.
- [ ] Somente após viabilidade demonstrada, integrar e testar expiração, cancelamento e nova exigência de verificação.

## Etapa 1 — Catálogo e leitura

- [x] Criar estrutura do frontend React/TypeScript e backend FastAPI.
- [x] Configurar PostgreSQL, migrações, armazenamento persistente e ambiente de execução.
- [x] Criar áreas de análise e vínculos com processos.
- [x] Implementar importação de PDFs em lote, com progresso persistente.
- [x] Preservar originais e identificar reenvio do mesmo arquivo pelo hash.
- [x] Extrair texto por página e executar OCR quando necessário.
- [x] Sugerir limites dos documentos no PDF consolidado e permitir revisão.
- [x] Implementar catálogo, filtros e busca textual.
- [x] Abrir arquivos na página de origem e salvar observações com referências.

**Aceite:** importar PDFs de processos relacionados, encontrar um documento por número ou termo, abrir sua página de origem e corrigir sua segmentação. Reenviar um arquivo não deve criar duplicações indevidas.

## Etapa 2 — Inventário Anatel e leitura sob demanda

A prova prática do conector pode ocorrer em paralelo à etapa 1. A prioridade é listar os documentos antes de obter seus conteúdos. A consulta inicial por número não inicia download em lote.

**Implementação v0.2:** a prova prática identificou Cloudflare na pesquisa por número. O aplicativo sinaliza a verificação e permite informar o link público da listagem obtido no navegador; esse caminho e o leitor HTML foram validados na instalação da Anatel. A coleta direta por número somente prossegue quando a origem não exigir interação. Há consulta em lote, histórico, comparação, leitor, cache comprimido e preservação offline. Busca no teor HTML, download/importação seletiva de anexos pelo conector e citações por trecho seguem pendentes.

### 2A — Inventário de documentos

- [x] Validar consulta pública por número na instalação da Anatel.
- [x] Conferir listagem, paginação, tipos de conteúdo e mecanismos de acesso.
- [x] Consultar um ou vários números e salvar somente o inventário: número SEI, tipo, descrição, datas, unidade, vínculo com processo e origem, quando disponíveis.
- [x] Registrar data da consulta, itens listados e disponibilidade observada; manter como desconhecido o formato ou acesso ainda não verificado.
- [x] Exibir todos os itens listados, inclusive aqueles cujo teor não pôde ser acessado.
- [x] Atualizar o inventário incrementalmente, preservando o histórico e destacando itens novos ou alterados.
- [x] Conciliar o inventário com os PDFs já importados, sem gerar cópias redundantes.

**Aceite 2A:** consultar processos de teste e conferir o inventário com a consulta manual, incluindo paginação. A operação deve funcionar sem obter ou gravar o conteúdo dos documentos. Falhas de consulta e itens sem acesso precisam permanecer explícitos.

### 2B — Texto e arquivos sob demanda

- [x] Disponibilizar ações separadas de leitura, abertura na origem e salvamento offline para o texto HTML, conforme as capacidades verificadas de cada item.
- [x] Obter o teor apenas quando o usuário abrir ou selecionar documentos para processamento; exibir HTML sanitizado quando o SEI fornecer essa representação.
- [x] Preservar estrutura útil de títulos, parágrafos e tabelas, removendo conteúdo ativo do HTML.
- [ ] Para PDFs e anexos, obter o arquivo somente quando solicitado; aplicar extração ou OCR apenas ao material escolhido.
- [x] Usar cache temporário com limites de espaço e validade; permitir limpar o cache sem perder o inventário, os PDFs importados ou conteúdos explicitamente salvos.
- [x] Permitir salvar uma versão textual compacta para uso offline, sem gerar PDF automaticamente a partir de documentos HTML.
- [ ] Indexar o teor dos textos HTML para pesquisa.
- [x] Registrar origem, número SEI do item, instante da consulta e hash da representação consultada.
- [ ] Implementar citações e anotações de texto HTML por seção ou trecho/versão, sem inventar páginas de PDF.
- [x] Distinguir "Apenas listado", "Conteúdo em cache", "Salvo para uso offline" e situações de conteúdo indisponível ou interação necessária.
- [x] Explicitar o alcance atual das buscas: inventário por metadados e PDFs pelo texto extraído; pesquisa no teor HTML e IA ainda indisponíveis.
- [ ] Ao implementar pesquisa no teor HTML e IA, limitar o alcance ao conteúdo efetivamente obtido e indexado, com versão e fonte.
- [x] Tratar sessão expirada, alteração na origem e perda de acesso sem substituir uma versão já salva ou apresentar conteúdo antigo como consulta atual.

**Aceite 2B:** abrir um documento textual sem criar PDF local; conferir o texto contra a fonte; ler e salvar offline apenas os itens escolhidos; limpar o cache preservando o inventário e as versões salvas. Testar também um PDF, um item sem conteúdo disponível e uma situação que demande interação. A viabilidade de cada acesso depende da prova prática na instalação da Anatel.

## Etapa 3 — Organização transversal

- [ ] Criar taxonomia de assuntos por área de análise.
- [x] Relacionar assuntos a processos, documentos e trechos (por regras, sem correção manual).
- [x] Identificar participantes e seus papéis com fontes (por regras, com correção manual).
- [ ] Sugerir relações e aliases sem unir homônimos automaticamente.
- [ ] Permitir confirmar, corrigir ou rejeitar sugestões.
- [ ] Implementar linha do tempo e exportação do catálogo.

**Aceite:** reunir documentos de processos distintos pelo assunto; preservar fontes, papéis e correções manuais após reprocessamento.

## Etapa 4 — Análise assistida

- [ ] Definir provedor configurável de IA e de embeddings.
- [ ] Acrescentar busca semântica à busca exata e textual.
- [ ] Implementar perguntas, resumos e comparações no recorte selecionado.
- [ ] Validar citações contra o material efetivamente recuperado.
- [ ] Registrar versões dos documentos e parâmetros da análise.
- [ ] Salvar resultados revisados como observações do usuário.
- [ ] Avaliar recuperação e respostas com perguntas e fontes conferidas.

**Aceite:** as citações abrem versões e páginas existentes; respostas indicam insuficiência de material e não confundem ausência de resultado com inexistência de documento.

## Validação de capacidade

Volume de processos, páginas, demanda de OCR, infraestrutura e provedor de IA serão medidos no piloto antes de estimar capacidade, custos e prazos.
