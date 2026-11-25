# #17 do Reco: roteiro da madrugada de 26/11 (e das duas seguintes, se precisar)

Para o executor que nunca viu a conversa: a aba `dev-f3` (sessão d2ed19d7, aberta pela dev-2f para `roadmap/2026-11-25-issue-17-noite-nova.md`)
agenda por `CronCreate` os dois horários abaixo. Leia primeiro o pedido, a seção «Noite de 26/11» e o «Adendo 5» do
roadmap `2026-11-16-issues-17-21-22-34.md` (a regra de leitura e o que cada corrida precisa).

- Cópia de trabalho: `C:\Dev\reco\.claude\worktrees\issues-reco`, ramo `wt/issues-17-21-22-34`. Nada de push, PR, GitHub.
- Som **só sintético**, **só das 04h00 às 06h00**, só com o «pode» do pedido (3 madrugadas no máximo: 26, 27 e 28/11).
- Pasta de trabalho da noite: `C:/Users/GABRIE~1/AppData/Local/Temp/claude/c237366b8a8ea80b/d2ed19d7-e751-4b1c-a08a-649c1ea2101a/scratchpad/noiteNN`
  (NN = 26, 27 ou 28). Nunca abrir, ler ou copiar nada de `~/Documents/Reco`; só a data dos arquivos.
- Editar texto só com Edit/Write (nada de sed/Python). Commit por pathspec, nunca `git add -A` nem `--no-verify`.

## 02h41 (cron 1, sem som): a prova do gravador sob a carga calibrada, em hora quieta

1. Confira a hora (`date`): entre 02h30 e 03h00. Nenhum comando em primeiro plano pode estar rodando.
2. Na cópia, com casa falsa (`H=$(mktemp -d); USERPROFILE=$H HOME=$H`): `python tools/test_captura_gil.py` (~4 min) e
   `python tools/carga_cpu.py` três vezes. Guarde as saídas.
3. Aplique a **regra de decisão do adendo 5, item 2**. Se mudar código: ruff, `test_captura`, `--autoteste`, revisão cega por
   `revisor-diff` (sem som, sem carga), commit por pathspec **antes das 03h30** e emenda do texto do adendo.
4. Grave os números em uma subseção «Madrugada de 26/11, 02h41» no roadmap das issues (commit por pathspec).

## 03h20: preparar a noite

1. `git status` sem alteração de código por commitar. `bash tools/noite17/preparar.sh <pasta da noite>` (base = `origin/master`,
   depois = topo do ramo; copia a ferramenta para `base/tools/`; gera o sinal **sem `-I`**).
2. Anote o md5 de `~/.reco_config.json` (`md5sum`), a memória livre e a hora. Confira na tomada
   (`powershell -NoProfile -Command "(Get-CimInstance Win32_Battery).BatteryStatus"` = 2) e o plano de energia.
3. `ListAgents`: avisar a dev-0d e a dev-9c; se não estiverem, as sessões `busy` (SendMessage curto: «vem carga pesada de CPU e
   som sintético da 04h00 até no máximo 06h00 neste PC»).

## 04h01 (cron 2): a noite

1. Hora entre 04h00 e 04h30 (depois de 04h30 as rodadas não cabem antes do limite 05h40: relate e marque a madrugada seguinte).
   `~/Documents/Reco` sem arquivo mudado nos últimos 5 min (o `noite.sh` confere de novo).
2. **Fumaça:** `bash <pasta>/noite.sh <pasta> sinal <pasta>/sinal-denso.wav 0540` (primeiro plano, ~2 min). Leia o `noite.log`: segue
   só se (adendo 5): sem linha `[toca] … SEM SOM`, `janelas_conf` ≥ metade, `RELOGIO` nos dois canais e `emitidos_s` a ±2% de
   60. Senão **para**, relata e a madrugada seguinte começa pela Parte A.
3. **Rodadas:** `bash <pasta>/noite.sh <pasta> rodadas <pasta>/sinal-denso.wav 0540` com `run_in_background`, e um `Monitor` com prazo
   (`timeout` e `tail -F` de `<pasta>/noite.log`, filtrando `###|REFAZ|PARADA|rodada|fim=|NOITE FIM|Traceback|FALHA`; rearmar a
   cada 30 min). Duram ~1h10.
4. **Repouso:** quando as rodadas acabarem e ainda antes das 05h50: `bash <pasta>/noite.sh <pasta> repouso`.
5. **Fim:** avisar de novo as mesmas sessões; conferir que não sobrou carga nem filho do som
   (`Get-CimInstance Win32_Process` com `while True|toca_processo`), o md5 do config igual e que o app não foi aberto.
6. **Leitura** pela F5-D9 e adendos 1 a 5, sem mudar nada depois de ver número; linhas cruas (inclusive as `[carga cpu]` e `descont=`)
   numa seção «Resultado (data)» do roadmap das issues; classificar os avisos (adendo 5, item 3); commit por pathspec.
7. **Passou:** não gere instalador. No `cerebro/pessoal/contigo.md`, atualize o item «Reco #17» (não crie outro) com uma linha leiga:
   «passou; pode lançar e instalar a 0.3.3?» (P). **Não passou:** se a falha é nova ou tem causa consertável sem Rust, volte à Parte A
   (02h41 do dia seguinte, `CronCreate` de novo) até o teto de 28/11; se é a mesma falha sem nada novo para mudar, pare e relate.
8. Encerramento (só quando a noite acabou ou o teto passou): diário `cerebro/pessoal/diario/<data>/<HHMM>-<sid8>-reco-noite.md` +
   `python cerebro/scripts/compilar_fragmentos.py raiz --escrever`, hub `cerebro/projetos/reco.md`, `## Resultado (<data hora>)` no fim
   do pedido, UM `SendMessage` à dev-2f (se não estiver no `ListAgents`, vai ao `contigo.md`), `Segundo plano: nada aberto`, e por
   último `python ~/.claude/skills/despachar/fechar_aba.py`.
