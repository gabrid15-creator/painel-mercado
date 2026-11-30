# Quadro de tarefas: chat do Projeto × Claude Code (desde 26/11/2026)

Duas conversas trabalham neste repositório. Este arquivo evita trabalho em dobro, sobrescrita e tarefa esquecida.

## Quem faz o quê
**Padrão: tudo é do CHAT** (Projeto dono no claude.ai).
**O CODE faz só o que o chat não consegue:** o que precisa buscar dados ao vivo nas fontes (Yahoo, FRED, CFTC, Cboe, DTCC, Tesouro). Testado no chat em 26/11: essas fontes são bloqueadas.
Exemplos do CODE: rodar o `coletor.py`/`dtcc.py` de verdade, incluir ou consertar fonte de dados, teste estatístico que baixa dados.
O chat faz o resto: PDFs da CME e `confere_cme.py`, robô do PC, textos e visual (Playwright funciona nele, dados pela branch `dados`), documentação e status.

## Regras (valem para os dois)
1. Começo: `git pull --ff-only` e ler este arquivo.
2. Só pegar tarefa da própria coluna "Dono". Antes de mexer, marcar `fazendo` com os arquivos, commit e push.
3. Arquivo listado numa tarefa `fazendo` do outro: não tocar.
4. Fim: `git pull --rebase`, commit, push; marcar `feito` com o commit e como desfazer; atualizar `PROJETO.md` e `HISTORICO.md`.
5. Nunca `push --force` na `main`. Conflito: parar e avisar o dono.
6. Precisa do outro: criar linha `aberto` com o dono certo. Não fazer por conta própria.
7. O CODE não edita os docs do Projeto no claude.ai. O chat copia o resumo daqui para `claude/painel/STATUS-painel.md`.

## Tarefas
| Estado | Dono | Tarefa | Arquivos / observação |
|---|---|---|---|
| feito | CHAT | Dono 30/11 15:05: preços do cone ao passar o mouse | 30/11. Desfazer: `git revert` do commit "Cone: preços ao apontar". Arquivos liberados |
| feito | CHAT | Dono 30/11 14:41: gravar cada toque nas paredes com os itens do checklist de Estratégias | 30/11. Desfazer: `git revert` do commit "Toques nas paredes". Arquivos liberados |
| feito | CHAT | Dono 30/11 13:55: cópia do TradingView igual ao painel (sem somar CME com GLD) | 30/11. Desfazer: `git revert` do commit "TradingView: barras dos 3%". Arquivos liberados |
| feito | CHAT | Dono 30/11 13:46: todas as barreiras com mínimo de contratos e espessura pela força no TradingView | 30/11. Desfazer: `git revert` do commit "TradingView: barreiras por força". Arquivos liberados |
| feito | CHAT | Dono 30/11 13:35: cópia para o TradingView com as maiores barreiras perto do preço | 30/11. Desfazer: `git revert` do commit "TradingView: barreiras perto do preço". Arquivos liberados |
| feito | CHAT | Dono 30/11 13:22: copiar as paredes do mapa para um indicador no TradingView | 30/11. Indicador no projeto: `claude/painel/Jireh_Paredes.pine`. Desfazer: `git revert` do commit "Botão copiar níveis". Arquivos liberados |
| feito | CHAT | Dono 30/11 13:04: cone do dia no painel, anotação diária de quanto andou e se ficou dentro, flips no placar | 30/11. Desfazer: `git revert` do commit "Cone do dia". Arquivos liberados |
| feito | CHAT | Dono 30/11 12:50: conferir cotações e conversões; corrigir a abertura do ouro de 30/11 | 30/11. Desfazer: `git revert` do commit "Ouro: abertura conferida". Arquivos liberados |
| feito | CHAT | Dono 30/11 12:43: botões do mapa legíveis e linha pontilhada da faixa de 80% no mapa | 30/11. Desfazer: `git revert` do commit "Mapa: faixa de 80%". Arquivos liberados |
| feito | CHAT | Dono 30/11 12:36: placar com zona de US$ 3 para mais e para menos | 30/11. Desfazer: `git revert` do commit "Placar: zona de US$ 3". Arquivos liberados |
| feito | CHAT | Pedido do dono 30/11 11:52: toque no mapa, maiores níveis em destaque, razão do GLD pela mediana, placar diário de onde o preço segurou | 30/11. Desfazer: `git revert` dos commits "Mapa sem pulo" e "Placar: vale só depois" (o segundo primeiro). Arquivos liberados |
| feito | CHAT | Recado 29/11: falha "Ouro: intradiário" às 19:55 (mercado fechado), conferência do site e k da faixa do ouro com GVZ velho | 29/11 20:50, coleta sem falha e `confere_faixa.py` com 0 falha. Desfazer: `git revert --no-commit 3f3a930 2468557 && git commit && git push`. Arquivo liberado |
| feito | CODE | URGENTE (antes de 29/11 20h ou na 1ª sessão): Yahoo mistura contratos no GC=F. Em 29/11 o fechamento diário é o dez. e a régua da CME no 0DTE saiu US$ -2,5 (esperado 26,1) | 29/11: o GC=F de 5 min é o GCG27 e a barra diária ao vivo é o GCZ26; régua estimada da série (−2,5) ia também ao intradiário e à CME. Agora o intradiário tem régua própria (`base_intra` 26,4) e a CME do 0DTE voltou a 26,4. Desfazer: `git revert` deste commit |
| feito | CHAT | Var. e série do ouro com a troca de contrato aplicada 2 vezes (`mi_rolagem.json`) | 29/11: uma troca por contrato e nenhuma quando o GC=F volta a ele. Desfazer: `git revert` do commit "Ouro: troca de contrato" |
| feito | CHAT | Coleta falhando desde 28/11 00:00: `cleveland_nowcast.json` acima de 100 MB | 28/11: texto bruto inteiro só no último dia; anteriores com os 3 meses mais novos (cerca de 8 MB). Desfazer: `git revert` deste commit (volta a falhar) |
| feito | CHAT | Varredura 28/11 00h25: aviso de arquivo acima de 40 MB e componentes do GitHub Actions atualizados | 28/11. Desfazer: `git revert` do commit "Varredura 28/11" |
| feito | CHAT | Pendências 27/11 14h40: ajustes de tela, `mi_niveis_sombra.json`, proteção dos históricos, alarme do boletim, tarefa agendada de 17/05/2027 | 27/11 14h50, coleta e alarme com sucesso. Desfazer: `git revert --no-commit 0929546 676eaa6 && git commit && git push`. Arquivos liberados |
| feito | CHAT | Pedidos do dono 27/11 13h08 e 13h13: mouse/toque no mapa; abertura pelo MT5; texto das 11h; MT5 em repositório separado; HAR + GVZ em sombra | 27/11 13h24, coleta sem falha. Desfazer: `git revert --no-commit 83936ad e055149 && git commit && git push`. Arquivos liberados |
| feito | CHAT | Confirmar o robô da CME no log de 27/11 | rodou 03:00 a 05:30 sem falha; boletim novo não saiu pelo feriado de 26/11 |
| feito | CHAT | CME 25/11 (ouro e iene) | 26/11 19:20, automático, 0 erro, commit 0bfd6c5. Desfazer: `git revert 0bfd6c5` |
| feito | CHAT | Limpeza de dados pessoais (nomes, e-mail, guias de transferência, importador antigo do Drive) | 28/11. Desfazer: `git revert` do commit "Limpeza de dados pessoais" |
| aberto | CHAT | CME iene de 24/11 | aguarda PDFs do dono |
| feito | CHAT | Recados URGENTES de Estratégias 27/11 (opções enxutas, paredes fixas, mapa, faixa única, abertura, mensal, régua em paralelo) | 031368e, 35e9d35, 8e82e55, d6f132c, 44f0d45 (11h28: mensal somado + GLD complementar). Desfazer tudo: `git revert --no-commit 44f0d45 d6f132c 8e82e55 35e9d35 031368e && git commit && git push` (só o 11h28: `git revert --no-commit 44f0d45 d6f132c`). Arquivos liberados |
| feito | CHAT | Recado de 27/11 12:22: grandes fora da faixa (1σ a 2σ) no mapa, digest, IA e conferidor; retirar a régua automática (xaus.com) | 27/11 12:32, no ar, 0 falha. Desfazer: `git revert 21f337c`. Arquivos liberados |
| aberto | CHAT | Régua pelo MT5: instalar no servidor previsto para 29/11 | painel já lê (só grava, exige 3 pregões). Falta o dono criar o repositório público `painel-regua`; depois chave só dele, compilar e instalar. Sem senha ou chave no repositório. Desfazer: `git revert --no-commit 83936ad b068249 7d489f4` |
| feito | CHAT | Recado FAIXA DO OURO (27/11 12:34), itens 1 a 3 | 27/11 12:47, no ar, 0 falha. Desfazer: `git revert --no-commit d6b8ae7 bd18942 448c8fe && git commit`. Arquivos liberados |
| feito | CHAT | Faixa do ouro item 4: HAR + GVZ em sombra | 27/11, rodando (placar 0 de 60). Desfazer: junto do commit 83936ad |
| aberto | CHAT | Remedir a régua da Vantage 1 vez por semana (próxima até 02/12) e na troca de contrato | candle M1 do MT5 no mesmo minuto; `REGUA` no `coletor.py` e constantes no `confere_opcoes.py` |
| feito | CODE | Conferir a coleta depois da troca de contrato do GC (ouro e níveis da CME coerentes) | 26/11: coerente (sem salto de ~US$ 29 entre 24 e 25/11; régua dez. + 1,9 = US$ 29,3; níveis GLD e CME em volta do preço). Só corrigido o texto `como` do `mi_geral` (dizia 6,5 fixo). Desfazer: `git revert` deste commit |
| aberto | CODE | Euro e franco na CME só se precisar de dado ao vivo; a leitura dos PDFs é do chat | combinar antes (não iniciado). Obs. 26/11: o Code voltou ao ambiente "painel-mercado" (Yahoo, FRED, DTCC etc. liberados; incluído `cdn-api.cboe.com`, para onde a Cboe agora redireciona o GLD.json) |
| feito | CHAT | Recados P1, P4, P5, P8, P9, P10, P11 (texto da IA), P12 e `mi_quant_diario.json` | 26/11, commit ef5f8c5, conferido na coleta 16:51. Desfazer: `git revert ef5f8c5`. Arquivos liberados |
| feito | CODE | P2 (prioridade): série do ouro ajustada por contrato (var 1d/5d/20d/ano, ATR, 52s, correlações, valor justo, CTA, score) | 26/11: `mi_rolagem.json` + razão da troca (var. do dia +1,63% → +0,81%). Desfazer: `git revert` deste commit |
| feito | CODE | P3: candle diário das moedas (correlação EURUSD x DXY errada), var 1d e sazonalidade por dia | 26/11: fechamento do dia = abertura da barra seguinte (Yahoo `=X`); EURUSD × DXY −0,93. Desfazer: `git revert` deste commit |
| feito | CODE | P6: put/call e skew do GLD pela reserva Yahoo (delta pela vol implícita, marcar fonte) | 26/11: delta Black-Scholes, todos os vencimentos, `fonte_gld`; skew 25Δ volta a gravar. Yahoo dá put/call 0,43 × Cboe 0,29 (diferença de fonte). Desfazer: `git revert` deste commit |
| feito | CODE | P7: `dtcc.py` só marcar dia coberto com arquivo fechado; ver 88 erros; avaliar mínimo > 5 negócios | 26/11: só arquivo fechado marca o dia; erros por rodada (os 88 eram acumulado de conexão derrubada); mínimo 10 negócios com janela 48/72 h. Desfazer: `git revert` deste commit |
| feito | CODE | P11 (resto): σ do NAS100 pelo VXN | 26/11: testado (dia ±1σ 77–78%, ±2σ 97,5%, 2001+), no `mi_faixa`, sem mapa. Desfazer: `git revert` deste commit |
| feito | CHAT | NAS100 (VXN) na tela e na IA; var. do dia do ouro desde a abertura; `feriado_eua` no diário quant; IA com mais espaço de resposta | 26/11 21:05, conferido na coleta. Desfazer: `git revert 2531c9b f8c09ec`. Arquivos liberados |
| feito | CHAT | Recados de 27/11: auditoria das opções (0DTE inválido, régua medida, trava na coleta, flip, charm, cadeia CME inteira) | 27/11 05:50, conferidor com 0 falha. Desfazer: `git revert --no-commit 3e0bedf~1..HEAD` dos commits "Opções do ouro" e "CME: busca do flip"; originais dos registros em `mi_invalidos.json`. Arquivos liberados |
| feito | CODE | Mapa do ouro não virou a sessão: 26/11 21:05 ainda "qua 25/11 20h a qui 26/11 20h" (moedas já em 26/11 20h) | 27/11: era o Yahoo (sem barras da CME desde 25/11 23h NY) + sessão pela última barra; agora pelo relógio, abertura estimada se faltar barra (`mapa.ab_estimada`). Desfazer: `git revert` deste commit |
| feito | CODE | Liquidez (Tesouro e Fed de NY) estoura o tempo em algumas coletas (26/11 20:16 e 21:01) | 27/11: o Tesouro (TGA) dá 504/lento; reserva FRED WTREGEN e o Fed de NY não cai junto. Desfazer: `git revert` deste commit |

Linhas `feito` com mais de 30 dias: apagar (o detalhe fica no `HISTORICO.md`).

## Detalhe dos números (auditoria de 26/11)
- P2: 26/11 16:25 o painel dava +1,64% no dia; abertura 3588,7 e preço 3564,3 (-0,68%); fechamento 25/11 no diário 3577,8. Causa provável: fator Vantage de hoje aplicado à série inteira após a troca do GC.
- P3: EURUSD x DXY +0,21 (20d) e -0,08 (250d); na semanal -0,83.
- P6: desde 23/11 delta 0, `gld_skew25` não grava; `gld_total` só até 40 dias (0,44 contra 0,29).
- P7: USDCHF com 7 a 8 negócios, GBPUSD com 10.
