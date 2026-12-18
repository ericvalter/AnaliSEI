# AnaliSEI — Validação da versão 0.2

Data: 17/12/2026. Implementação de inventário Anatel e leitura textual sob demanda.

## Verificações executadas

- **54 testes automatizados do backend passaram**, incluindo os fluxos anteriores de PDF e os novos testes de inventário, HTML, cache e autorização por análise.
- **Build React/TypeScript concluído**, com verificação de formatação.
- **Ruff e formatação Python aprovados**.
- **Teste no Chromium do fluxo anterior de PDFs aprovado**: análise, cadastro, importação, busca, leitor PDF, observações, segmentação, exclusão, reimportação e tela móvel.
- **Teste no Chromium do inventário aprovado**, usando respostas SEI sintéticas: verificação necessária, fornecimento de link público, listagem, acesso restrito, leitura com tabela, salvamento offline, limpeza do cache, reabertura após recarga, atualização com falha preservando dados, busca nos metadados e tela móvel.
- **Migrações SQLite em banco isolado aprovadas**: upgrade, verificação sem diferenças contra os modelos, downgrade da nova etapa e novo upgrade, com preservação de registro da etapa anterior.
- **SQL da migração PostgreSQL gerado**, incluindo tipos BYTEA e índice parcial de consultas ativas. Não foi executado um servidor PostgreSQL nesta sessão.

## Prova prática na Anatel

A consulta pública foi validada no navegador em um processo de teste, com **91 protocolos: 90 documentos e um processo relacionado**. A mesma listagem foi lida pelo conector HTTP usando o link público fornecido pela consulta, com conciliação de todos os 91 registros e sem obter o teor dos documentos durante o inventário.

Foi aberto sob demanda um documento HTML da listagem. O conector recuperou texto e tabela sem gerar PDF. A demonstração não pressupõe acesso ao conteúdo de itens restritos.

A pesquisa por número na instalação observada usa verificação Cloudflare. O conector detecta o desafio e interrompe a operação antes de submetê-lo. A interface orienta o usuário a concluir a consulta no navegador e fornecer o link da página de listagem; as atualizações seguintes reutilizam o link válido. Não há resolução automática de CAPTCHA ou reutilização de credenciais de login.

Não foram incorporados aos testes ou ao repositório HTMLs reais, cookies, tokens de sessão, links assinados da demonstração ou conteúdo dos autos. Os testes usam respostas sintéticas com a estrutura observada.

## Casos cobertos

| Área | Resultado verificado |
|---|---|
| Listagem | Documentos públicos, itens restritos e processos relacionados permanecem identificados |
| Cobertura | Divergência da contagem resulta em listagem parcial, preservando itens anteriores |
| Atualização | Reconsulta mantém identidades e compara metadados; falhas não apagam inventário |
| Fila | Consultas pendentes repetidas são reutilizadas; trabalhos com lease expirado são recuperados |
| Origem | Apenas HTTPS e rotas públicas previstas da Anatel; redirecionamento externo rejeitado |
| Texto | Identidade do documento conferida; tabelas preservadas; scripts, imagens remotas, formulários e atributos ativos removidos |
| Arquivos externos | Tipo binário sinalizado; conteúdo não armazenado pelo leitor textual |
| Cache | Compressão, expiração, limpeza e limite com remoção das entradas temporárias mais antigas |
| Offline | Versões salvas sobrevivem à limpeza, à indisponibilidade da origem e à obtenção de nova versão |
| Concorrência | Alteração de metadados durante a obtenção de texto impede salvar a leitura como atual |
| Escopo | Consultas, itens, textos e limpeza do cache respeitam a análise selecionada |
| PDFs existentes | Conciliação exige número SEI explícito e vínculo com o mesmo processo |

## Limites conhecidos

A origem pode expirar links ou exigir interação adicional; uma consulta sem acesso não é registrada como completa. O conector usa o HTML público observado e sinaliza mudança de estrutura ou resposta incompleta.

A busca do inventário cobre metadados. Pesquisa no teor dos textos HTML, consultas por IA, anotações por trecho do HTML e aquisição de anexos pelo conector seguem para uma próxima entrega. PDFs já importados mantêm a busca e o leitor existentes.

O limite de cache é aplicado por análise e não inclui versões explicitamente salvas. Textos salvos e o histórico dos inventários ocupam armazenamento persistente. A compressão não elimina esse custo.

Os testes de interface usam o modo local/SQLite e transporte remoto simulado. O teste real verificou o adaptador HTTP contra a Anatel, não a instalação Docker do usuário.
