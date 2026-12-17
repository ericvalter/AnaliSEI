# Validação da versão 0.1

Validação realizada em 17/12/2026, com PDFs sintéticos e bancos temporários. Nenhum processo real integra o código ou os testes.

## Resultados

| Verificação | Resultado |
|---|---|
| Integração da API e processamento | 19 testes aprovados com SQLite |
| Compilação da interface | TypeScript e build Vite aprovados |
| Fluxo no navegador | Aprovado no Chromium, com dados temporários |
| Migração SQLite | Aplicação do esquema inicial aprovada |
| Migração PostgreSQL | Aprovada em PostgreSQL 16.2 temporário, incluindo índice GIN |
| Busca PostgreSQL | Importação, busca sem acentos e flexão linguística aprovadas |
| OCR de uma página realmente digitalizada | Aprovado com Tesseract e idioma inglês no ambiente de teste |
| Configuração Compose | YAML, serviços, volumes e exposição local conferidos |

O teste do navegador percorre criação de análise, cadastro de processo, importação de PDF, conclusão da leitura em segundo plano, busca com acentos, abertura da página física 2, observação, sugestão de separação por rodapés, salvamento, recarga e layout de 390 pixels. Não houve erros JavaScript nesse percurso.

Os testes da API incluem arquivos inválidos, protegidos, acima dos limites, duplicados, isolamento entre áreas, vínculos de processos, filtros, paginação, rejeição de lacunas e sobreposição de páginas, revisão concorrente, preservação das observações, recuperação de tarefa interrompida e nova leitura seletiva.

O teste de OCR inclui um corpo de documento em imagem com rodapé textual. Isso verifica que a presença de texto no rodapé não faz o sistema ignorar a imagem que contém o conteúdo principal.

## Limites desta validação

- Docker não está disponível no ambiente de desenvolvimento utilizado. O build da imagem e a execução conjunta de PostgreSQL 17, Redis, Celery e scheduler pelo Compose ainda exigem uma execução no Docker Desktop ou servidor de destino.
- A fila persistente em modo local foi usada no teste de navegador. O transporte Redis/Celery não foi exercitado de ponta a ponta nesta sessão.
- O ambiente de teste tem OCR em inglês. A imagem Docker especifica o pacote português, mas esse pacote e a leitura em português devem ser conferidos na primeira execução da imagem.
- Os exemplos não medem desempenho ou exaustividade em processos volumosos. A busca reflete apenas o conteúdo efetivamente extraído.
- A sugestão de separação depende de rodapés SEI explícitos e consistentes. PDFs sem esse padrão continuam permitindo separação manual.
- O piloto é individual, local e sem autenticação. A área de análise delimita o recorte documental; não representa ainda um sistema de permissões entre usuários diferentes.
- A coleta no SEI, assuntos, participantes, linha do tempo e IA permanecem nas próximas etapas.

## Primeiro teste com documentos reais

1. Iniciar o Compose e aguardar o serviço web ficar saudável.
2. Criar uma área com o objetivo do trabalho e cadastrar dois processos relacionados.
3. Importar um PDF textual e um PDF digitalizado, observando a cobertura de leitura.
4. Conferir manualmente um resultado de busca e sua página de origem.
5. Revisar a separação de documentos e salvar uma observação.
6. Reenviar o mesmo PDF e verificar a indicação de duplicação.
7. Reiniciar os serviços e conferir a permanência dos arquivos e das observações.

O roteiro está preparado para a próxima validação; sua execução com arquivos reais não foi realizada nesta versão.
