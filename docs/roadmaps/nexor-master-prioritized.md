# Nexor (ProjetoJocasta) — Roadmap mestre priorizado

**Atualizado:** 2026-12-23 · **Código-fonte correto:** `NeuberJone/ProjetoJocasta` · **Entrada:** `Nexor.py` · **Versão do código:** `core/version.py = 1.6.103`.

> Este é o **Nexor Python/Tkinter existente**, não a reconstrução C#/WPF do repositório separado `NeuberJone/Nexor`. O roadmap criado naquele outro repositório **não descreve este código**. Preservar [roadmap de modernização](nexor-modernization-roadmap.md), [estado atual](../architecture/current-state.md), [dívida técnica](../architecture/technical-debt.md) e [CHANGELOG](../../CHANGELOG.md).
>
> **Legenda:** [x] implementação documentada no repositório; [~] implementação existente com validação/limites pendentes; [ ] ainda planejado. Não foram executados testes nem homologação em impressoras nesta revisão.

## Priorização

| Ordem | Prioridade | Trabalho | Critério de saída |
|---|---|---|---|
| 0 | P0 | Auditoria da versão 1.6.41, segurança de dados e testes | Build/CI/smoke executável e restauração testada |
| 1 | P0 | Confiabilidade de Operação, Planejador, Registros e relatórios atuais | Fluxos reais sem regressão, IDs e histórico preservados |
| 2 | P0 | Rede SMB, concorrência SQLite e backup | Política de acesso e recuperação homologadas |
| 3 | P1 | Neo Estampa + JetPrime/PrintXP incremental | Importações repetidas sem duplicar e com origem auditável |
| 4 | P1 | Conciliação, reposições, métricas de produção | Indicadores reproduzíveis e divergências explicadas |
| 5 | P1 | Modularização incremental do Python | Testes sem Tk, compatibilidade de UI/arquivos preservada |
| 6 | P2 | UX, pesquisa unificada e ocorrências | Menos passos, sem perder funções e temas |
| 7 | P2 | Planejamento e materiais/retalhos | Movimentos e disponibilidade rastreáveis |
| 8 | P2 | Integração ampliada com PXToolBox | Contratos versionados e teste conjunto |
| 9 | P3 | Analytics, previsões e multiestação | Métricas confiáveis e arquitetura medida |
| 10 | P3 | Instalador/ecossistema e sincronização opcional | Aplicativo continua independente e local-first |

## 0 — P0: estabelecer baseline real

- [x] Python 3.13 / Tkinter; `Nexor.py`, `core/`, `modules/`, SQLite `printlogs.db` e `Nexor.spec` documentados.
- [x] Runner isolado de testes, workflow CI Windows/Linux, logging, validação e gravação atômica JSON, PBKDF2 e APIs de backup/diagnóstico SQLite documentados.
- [x] Smoke isolado da UI (seis páginas, oito temas) e inspeção de build isolado documentados.
- [x] Divergência documental corrigida (01/12/2026): README alinhado à **1.6.84** real de `core/version.py` (estava preso em 1.6.66).
- [x] Executado 01/12/2026: suíte isolada (`scripts/run-tests-isolated.py`, bases/AppData sandboxed) com **766 casos, todos OK**; `compileall` de `core/modules/Nexor.py/scripts` limpo; smoke de UI isolado (`scripts/smoke-ui-isolated.py`, seis páginas/oito temas) OK; `dist\Nexor-1.6.84.exe` já existia de um build feito no mesmo dia (11:26, antes do commit 454ef74) e foi iniciado/confirmado rodando nesta máquina em ambiente sandbox (AppData/TEMP isolados), depois finalizado. CI (workflow do repositório) não foi disparado nesta rodada.
  - **Achado da auditoria:** o `.exe` congelado (PyInstaller onefile) roda como processo bootloader + processo filho separado; `Stop-Process` no processo iniciado mata só o bootloader e deixa o filho (nome igual, PID diferente) rodando e com a pasta `_MEI*` extraída em uso, impedindo limpeza do diretório temporário. Qualquer automação futura que precise encerrar o `.exe` programaticamente (ex.: script de instalação/atualização) precisa encerrar pelo nome do processo, não só pelo PID retornado ao iniciar.
- [x] **02-03/12/2026, série de correções reais de produção (1.6.85 → 1.6.88, ver `CHANGELOG.md`):** nome duplicado da máquina no comprovante normal; rotação do impressor aplicada por engano ao Gabarito mobile; blocos sintéticos (avanço/"não encontrado") saindo deitados no Gabarito mobile; busca de arte original limitada ao dia exato de impressão (sem olhar pra pastas de dias anteriores onde o operador às vezes arquiva antes — achado real com rolo de produção); pasta do comprovante mobile virou configurável; observação do operador (`Job.observacao`) passou a aparecer na miniatura, abaixo do nome do arquivo; comprovante mobile voltou a ser só PDF (JPG removido, pedido do usuário). Suíte isolada em 780 casos, todos OK; `compileall` limpo; `dist\Nexor-1.6.88.exe` construído e confirmado. Nenhum commit feito ainda — mudanças seguem só no diretório de trabalho até autorização explícita.
- [x] **23/12/2026, novo tema de comprovante "Mint" (1.6.103, ver `CHANGELOG.md`):** terceiro tema visual do comprovante de fechamento de rolo (Operação/Planejador), ao lado de Clássico e Prisma — mesma arquitetura e dados (`core/mint_report.py`, reaproveita `PrismaReportData`/`_build_prisma_report_data`), paleta/tipografia/layout seguindo o mockup real `Referencia/Rolo.jpg`. Inclui visualização "Mint Dark" (só pré-visualização em tela, nunca PDF/JPG de produção — garantido estruturalmente: `export_pdf`/`export_pdf_continuous` não têm parâmetro `dark`) e modo de impressão econômico (remove preenchimentos coloridos, preserva toda a informação). Configurável em Configurações · Exportação. Suíte isolada em **861 casos, todos OK** (34 novos em `tests/test_mint_report.py`); `compileall` limpo; amostras reais de PDF/JPG (normal, resumido, espelhado, econômico, preview dark) em `build/mint-samples/`. Nenhum commit feito — mudanças seguem só no diretório de trabalho, por instrução explícita do usuário de não rodar nenhum comando git nesta tarefa.
- [ ] Testar backup/restauração de verdade, retenção, corrupção, migrações e falha durante escrita, sempre em bases descartáveis — cobertura automatizada já existe e passou (`tests/test_backup_restore_drill.py`, incluída nos 766 casos acima); fica pendente só o ensaio manual com SMB/rede real.
  - **Topologia confirmada (29/12/2026):** `base_dir` é local em cada estação (M1/M2/M3 não compartilham `printlogs.db` nem sincronizam entre si) — não há lock concorrente cruzando a rede pra testar; o cenário real é levar o backup pra **fora da máquina** via rede.
  - **Caminho feliz testado (29/12/2026):** `backup_database()` escrevendo direto num compartilhamento SMB real (pasta descartável `nexor-teste-backup`, apagada ao final) — 80 KB copiados em 0,203s, `diagnose_database` saudável, e restauração confirmada com consultas reais da aplicação (`list_rolls`/`get_roll_orders`/`get_roll_summary`) batendo com os dados originais.
  - **Pendente, deixado explicitamente em aberto pelo usuário (29/12/2026):** queda de rede no meio do backup, corrupção induzida e retenção. Não há janela "fora do horário de produção" (produção roda o dia todo) e a alternativa proposta — bloquear só a porta SMB desta máquina por firewall, pra não afetar outras conexões no mesmo share — ainda não foi autorizada.
- [x] Logs e hashes verificados por leitura de código (01/12/2026): `core/logging_config.py` sanitiza exceções (sem mensagem/locais/segredos, só tipo + errno/sqlite_errorcode) e todo chamador de `log_exception` no repositório usa mensagem fixa, sem interpolar nomes de arquivo/pedido/operador; `core/passwords.py` confirma PBKDF2-HMAC-SHA256 com salt e migração de SHA1 legado só após autenticação correta. SHA1 usado em `core/order_pdfs.py`/`core/print_pattern.py`/`core/printlogs_db.py` é só identidade/dedup de conteúdo, não segredo. Permissões de arquivo (ACL/chmod) não são definidas explicitamente em nenhum lugar — depende do padrão do perfil Windows/SMB; sem mudança nesta rodada. Política de atualização de dependências permanece sem hashes/pinning reforçado, como já registrado em [dívida técnica](../architecture/technical-debt.md).
- [x] Nenhuma base real foi alterada ou migrada durante esta auditoria — testes e smoke correram só em sandboxes descartáveis (`build/test-runs`, `build/ui-smoke`, pasta temporária apagada após o smoke do `.exe`).

## 1 — P0: preservar e estabilizar módulos existentes

### Operação

- [x] Importação TXT Neo, classificação de máquina/tecido/tipo/operador, itens e espaços, blocos, fechamento/edição de rolos, PDF/JPG e histórico documentados.
- [x] Metragem real por `HeightMM/1000`; espaço separado de impressão; não descontar 1 m arbitrário por troca de tecido.
- [x] Rolo de teste com sufixo `_TESTE` e exclusão de alertas de pedido já impresso/exportação de contexto (1.6.41).
- [x] Observações e pedido por linha nos comprovantes (1.6.40).
- [~] Validar importação/fechamento/edição/exportação com arquivos reais anonimizados M1/M2, rolos normais e testes, Undo operacional e falhas parciais.
  - **29/12/2026, layout do comprovante Mint corrigido com dados reais (1.6.107):** achado do usuário com o rolo real `M1_N_29-12-2026_0318` (49 impressões, 271,75 m tecido + 9,00 m espaço = 280,75 m, reconstruído e conferido byte a byte a partir do `printlogs.db` real, só leitura). Dois bugs novos confirmados em `core/mint_report.py` (não o mesmo da 1.6.106 — a amostra citada tinha sido exportada ainda em 1.6.105): coluna Pedido/Tecido sem limite de largura aplicado ao desenho (vazava sobre Arquivos/Total com nome composto, ex. real "COM PRIMOS") e `_continuation_header` sem ajuste de largura (cortava com roll_id longo). Corrigidos com a mesma técnica de fonte dinâmica já usada no nome do rolo/título de seção — nunca trunca texto. Margem lateral do Mint reduzida de 40pt pra 16pt (constante só deste módulo): comprovante mobile do mesmo rolo caiu de 1,347 m pra 1,153 m (-14,4%), paginado de 6 pra 5 páginas. Dois testes geométricos novos (confirmados falhando antes do fix, passando depois); suíte completa 869 passando, `compileall` limpo; `dist/Nexor-1.6.107.exe` reconstruído.
  - **Pendente, não incluído nesta rodada:** compactar blocos repetidos (agrupar impressões idênticas, mesclar "Espaço entre impressões" consecutivos) — mudança de risco mais alto, deixada pra uma fase separada.
  - **Achado operacional, não é bug de código:** processo antigo (`Nexor-1.6.106.exe`, PIDs 38872/14628) continua rodando depois do build de 1.6.107 — mesmo padrão já visto com 1.6.105/1.6.106 (bootloader + processo filho do PyInstaller onefile não encerram juntos). Precisa ser fechado manualmente (ou autorização pra eu fechar) antes da próxima exportação, senão ela sai pela versão antiga de novo.

### Planejador

- [x] Cálculo por pixels/DPI, filas, estimativas, rolos, pedaços de tecido, comprovantes e reabertura documentados.
- [~] Validar tamanhos, DPI, margens, espaço, rolos e retalhos em exemplos reais; separar cálculos da UI sem mudar resultados.

### Registros

- [x] Consulta de rolos, itens, eventos, versões anteriores, edição pelo módulo de origem e exportação explícita de contexto JSON para PXToolBox documentadas.
- [x] Exportação com `installationId` e `databaseId` para desambiguar origem; confirmação com mostrar arquivo/copiar caminho.
- [~] Validar pesquisas, reedição, versões e exportações com histórico grande e diferentes bancos.
- [ ] Criar testes de contrato para evolução do JSON, sem confundir etiqueta de pedido informada com identificador comercial formal.

## 2 — P0: rede, concorrência e resiliência

- [~] SQLite usa journal DELETE, timeout e rollback; isso **não certifica** segurança de escrita compartilhada via SMB.
- [ ] Inventariar estações, quem escreve no mesmo `printlogs.db`, desconexões e volume.
- [ ] Testar concorrência e perda de rede em ambiente descartável; definir operação segura e recuperação.
- [ ] Avaliar serviço local/central com acesso coordenado ou banco servidor se a concorrência exigir; não ativar WAL sobre SMB como atalho.
- [ ] Proteger configurações JSON compartilhadas contra conflito de escrita.
- [ ] Garantir reconciliação quando arquivo PDF/JPG for gerado mas registro no banco falhar.

## 3 — P1: ingestão Neo + JetPrime/PrintXP

> **Esta seção estava desatualizada (corrigida 01/12/2026)**: marcava tudo como `[ ]`, mas boa parte já está implementada e validada contra dados reais de produção — ver `modules/operacao/m1_check.py`, `modules/operacao/print_check.py`, `modules/operacao/parser.py` e o `CHANGELOG.md` (entradas de 11-23/11/2026).

- [x] Formatos reais já inventariados e documentados em código: log por-arquivo (JetPrime/Mimaki, seções `[General]`/`[Costs]`/`[N]`, inclusive ink `InkML`/`KDots`) e log diário físico da M1 (RIP, formato chinês, encoding `gb18030`, campos `作业ID`/`作业状态`/`错误码`). Validado contra 163 logs diários (~9 meses, 10.140 lotes) e 277 logs por-arquivo reais do usuário — ver docstrings de `m1_check.py`/`print_check.py`. Os exemplos reais usados ficam só localmente em `Referencia/` (pasta no `.gitignore`, nomes de pedido reais, não anonimizados) — nenhum exemplo anonimizado foi preparado para compartilhamento fora da máquina do usuário.
- [~] Parsers já separados por fonte (`parser.py` = log por-arquivo da Operação; `m1_check.py` = log diário físico M1; `print_check.py` = impressão incompleta via `[Costs]`) e cada exportação grava `app_version` + `source_hash` do conteúdo (`core/printlogs_db.py`). Falta: versionar o PARSER em si (hoje só a versão do app fica gravada) e guardar/rastrear o arquivo de log bruto original, não só o resultado já interpretado.
- [~] Importação já é idempotente por conteúdo: `import_log_files` (`parser.py`) pula arquivo já importado (`already_imported`) ou com métrica inválida (`skipped_invalid`), e duplicidade entre rolos **avisa, nunca bloqueia** silenciosamente (consistente com a regra já adotada no projeto). Falta validar explicitamente a tolerância a um arquivo ainda sendo escrito pelo RIP no momento da importação (sem caso real documentado desse cenário específico).
- [x] Máquina mapeada por identificador confiável: `find_printer_by_computer_name` (`core/printers.py`), a partir do `ComputerName` do próprio log — não por pasta/caminho.
- [x] Arquivos chegam de pastas locais/rede configuráveis por caminho (ex.: `Z:\...`), sem acoplamento a uma letra de unidade fixa — já é só um caminho configurado em Impressoras.
- [x] Dados Neo originais e compatibilidade histórica preservados — nenhuma migração destrutiva encontrada; `_OPERACAO_MODULE_NAMES` continua reconhecendo rolos exportados antes do rebrand pra Nexor (`payload["module"] = "PXPrintLogs"`).

## 4 — P1: métricas e conciliação

> **Também corrigida 01/12/2026** — ver `core/printlogs_db.py:compute_machine_metrics`/`reconcile_planned_vs_logged`, `modules/registros/ui.py` (aba "Métricas"/"Reconciliação") e `modules/operacao/m1_check.py`/`print_check.py`.

- [x] Cruzamento Neo × log físico já evita 1:1: `m1_check.find_physical_job` casa por fila FIFO (lote físico só é resolvido quando tem resultado, nunca pula um lote preso) — explicitamente desenhado pra não presumir correspondência 1 arquivo = 1 lote. `reconcile_planned_vs_logged` cruza, por outro eixo, o estimado pelo Planejador (pixels/DPI) com o medido pela Operação (log real), por par pedido/tecido.
- [~] Distingue produção válida (`STATUS_OK`), erro de impressão (`STATUS_ERROR`), impressão incompleta (`print_check`, por `PrintHeightMM` vs `HeightMM`), espaço/avanço (`is_gap`) e tempo (fila→resultado, `extract_speed_samples`). Falta: tinta (`InkML`/`KDots` já vêm no log por-arquivo, mas nunca são lidos/exibidos em nenhuma tela) e uma distinção explícita de tempo ativo vs parado (hoje é só fila+impressão somados).
- [~] Velocidade média (m/min) já é calculada a partir de logs reais (`extract_speed_samples`, usada em "Detectar velocidade de log(s)"), mas é uma ferramenta de configuração de impressora, não um indicador de eficiência/perdas documentado; não há fórmula de eficiência mecânica nem de perdas.
- [x] Rastreabilidade: `M1CheckResult.detail` sempre cita lote/horário/código; estados "sem correspondência"/"formato não reconhecido" marcam incerteza explicitamente em vez de inventar um número.
- [~] Painel por máquina existe (`compute_machine_metrics`, filtra por período, soma metragem/avanço/duração por máquina, nunca mistura Planejador com Operação) e Registros tem abas "Métricas" e "Reconciliação" — mas a quebra é por máquina+período, ainda sem dimensão própria de tecido/rolo/operador na mesma tela.

## 5 — P1: arquitetura modular, sem reescrita prematura

- [ ] Mapear dependências atuais, imports com efeitos de UI e caminhos de configuração.
- [ ] Extrair cálculos e parser puros de `modules/planejador.py` e interfaces de Operação/Configurações gradualmente.
- [ ] Desacoplar relatórios e regras compartilhadas, preservando APIs públicas, formato de banco, CSV, JSON, PDF e nomes de arquivos.
- [ ] Reforçar testes de regressão antes de mover cada módulo.
- [ ] Não converter automaticamente para C#/WPF nem substituir o Nexor Python sem decisão explícita de migração.

## 6 — P2: UX e rastreabilidade operacional

- [ ] Pesquisa unificada de rolos, etiquetas de pedidos informados, arquivos, eventos e versões.
- [ ] Ocorrências, erros e reposições com operador, motivo e histórico.
- [ ] Melhorar navegação, contraste, acessibilidade e produtividade mantendo oito temas e funcionalidades.
- [ ] Expandir smoke de diálogos, relatórios e resolução.

## 7 — P2: planejamento e estoque

- [x] Planejador e cadastro/uso de pedaços de tecido já existem; não recriar do zero.
- [ ] Formalizar estoque físico: rolos de tecido, retalhos, dimensões, localização, reservas, consumo, ajustes e devoluções.
- [ ] Distinguir rolo físico de tecido, rolo operacional de impressão e mapa de Nesting.
- [ ] Vincular planejamento ao executado, com revisão e rastreabilidade de divergências.
- [ ] Respeitar largura, orientação e restrições físicas do tecido; dados devem alimentar o Nesting por contrato.

## 8 — P2: PXToolBox

- [x] Contrato inicial: exportação **manual** de contexto JSON, sem abrir PX/Corel e sem sincronização automática.
- [ ] Versionar contrato de tecido/retalho, mapa, revisão, origem, identificadores idempotentes e consumo.
- [ ] PXToolBox controla geometria/Nesting; Nexor controla materiais, produção e consumo.
- [ ] Importar mapas planejados e comparar com logs de execução sem modificar dados originais silenciosamente.
- [ ] Testes conjuntos, tolerância a versões diferentes e operação independente.

## 9 — P3: expansão controlada

- [ ] Analytics histórico, alertas e previsões somente com métricas verificadas.
- [ ] Multiestação após testes reais de concorrência, latência e volume.
- [ ] Backup remoto e sincronização opcionais; manter operação local em falhas de internet.
- [ ] Integração futura com PX Ecosystem Manager preservando instalador independente.

## Gates de entrega

1. **Implementado** não equivale a **testado** nem a **homologado na fábrica**.
2. Nunca mudar banco, nomes de arquivos ou contratos históricos sem migração e rollback testados.
3. Cada etapa deve ter testes automatizados, dados sintéticos/anonimizados e validação operacional quando aplicável.
4. O fluxo existente de Operação/Planejador/Registros tem prioridade sobre telas novas.
5. Commits em inglês e nenhuma publicação sem autorização.

## Próximas três entregas recomendadas

**Atualizado 01/12/2026** — A, B e C originais (1.6.41) já avançaram bastante (ver itens 0/3/4 acima); as entregas abaixo substituem as anteriores.

**A — Rede/SMB (item 2):** inventariar estações que escrevem no mesmo `printlogs.db`, testar concorrência/perda de rede em ambiente descartável e decidir a política de acesso — nenhum bullet do item 2 está feito ainda, é o maior risco P0 em aberto.
**B — Homologação com arquivos reais (item 1):** os "[~]" de Operação/Planejador/Registros (undo, falhas parciais, histórico grande) continuam exigindo um ensaio guiado com o usuário, operando a tela de verdade — não é algo que dá para fechar só por auditoria de código.
**C — Fechar as lacunas reais do item 4:** tinta (`InkML`/`KDots`) parseada mas nunca exibida, e nenhuma fórmula de eficiência/perdas documentada — ambos pequenos, bem localizados, e com dados reais já disponíveis em `Referencia/` para validar.
