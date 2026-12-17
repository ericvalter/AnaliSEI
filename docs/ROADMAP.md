# AnaliSEI — Roteiro de implementação

Este roteiro deriva da [arquitetura inicial](ARQUITETURA.md). A etapa 1 possui uma primeira implementação funcional. As demais etapas seguem planejadas; o detalhamento de validação está em [Validação da versão 0.1](VALIDACAO_V0_1.md).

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

## Etapa 2 — Coleta Anatel

A prova prática do conector pode ocorrer em paralelo à etapa 1.

- [ ] Validar consulta pública por número na instalação da Anatel.
- [ ] Conferir listagem, paginação, tipos de conteúdo e mecanismos de acesso.
- [ ] Implementar conector isolado e coleta em lote.
- [ ] Registrar os documentos listados, incluindo os que não tiveram conteúdo obtido.
- [ ] Tratar falhas temporárias e situações que exigem interação do usuário.
- [ ] Implementar atualização incremental com histórico das coletas.
- [ ] Conciliar documentos coletados com PDFs importados.

**Aceite:** conferir o inventário coletado com a consulta manual de processos de teste. Todo item deve ter resultado explícito; falhas e conteúdos indisponíveis não podem aparecer como sucesso integral.

## Etapa 3 — Organização transversal

- [ ] Criar taxonomia de assuntos por área de análise.
- [ ] Relacionar assuntos a processos, documentos e trechos.
- [ ] Identificar participantes e seus papéis com fontes.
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
