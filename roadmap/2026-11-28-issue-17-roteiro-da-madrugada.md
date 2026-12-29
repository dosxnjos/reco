# #17 do Reco: roteiro da madrugada de 28/11 (a última das 3)

Para o executor que nunca viu a conversa: a aba `dev-22` (sessão d2ed19d7, aberta pela dev-2f/dev-fc para `roadmap/2026-11-25-issue-17-noite-nova.md`) agenda por
`CronCreate` os dois horários abaixo. É o mesmo passo a passo de `roadmap/2026-11-27-issue-17-roteiro-da-madrugada.md` (e do de 26/11 que ele cita). Leia antes,
no roadmap `2026-11-16-issues-17-21-22-34.md`: o «Resultado (27/11)» e o «Adendo 8» (e os adendos 5 a 7). **O que muda de 27/11 para 28/11:**

- Pasta de trabalho: `C:/Users/GABRIE~1/AppData/Local/Temp/claude/c237366b8a8ea80b/d2ed19d7-e751-4b1c-a08a-649c1ea2101a/scratchpad/noite28`
  (monte com `bash tools/noite17/preparar.sh <pasta>` da cópia `C:\Dev\reco\.claude\worktrees\issues-reco`; `dep` = topo do ramo, que já tem o conserto e o `real30` de 6 pares).
- **Volume do alto-falante (Resultado de 27/11):** estava em 2% a partir de ~04h26 e o microfone não ouviu o som (alinhamento sem sinal, todo `GATE` inconclusivo).
  Anote o volume de saída em **03h20** e em **04h00** (`powershell -NoProfile -ExecutionPolicy Bypass -File <scratchpad>/pre27/vol.ps1`, só leitura; o arquivo está em
  `C:/Users/GABRIE~1/AppData/Local/Temp/claude/c237366b8a8ea80b/d2ed19d7-e751-4b1c-a08a-649c1ea2101a/scratchpad/pre27/vol.ps1`). **O volume é do Gabriel: nunca mexer.**
  Se o `contigo.md` trouxer resposta dele sobre o volume (item «Reco #17»), siga-a. Se às 04h00 estiver abaixo de 10%, rode mesmo assim e leia o alinhamento como inconclusivo, dizendo-o.
- **Fumaça** (`sinal`): além dos critérios de sempre, `janelas_conf` ≥ metade **precisa** ser confirmado antes das rodadas; se a fumaça der `janelas_conf=0` com a `RELOGIO` ok, o som não chega ao
  microfone: **não rode as rodadas inteiras** (gastaria a última madrugada à toa); rode só `real30` e `repouso` (que não dependem do eco) e relate.
- **Ordem da noite:** `sinal`, `rodadas`, `repouso`, `real30` (6 pares, ~7 min; só dentro de 04h00 a 06h00), depois `diag` só se a hora for < 05h40 e só se algo pedir (em 27/11 o `diag` já mostrou 0 glitches sem presos).
  Comandos: `bash <pasta>/noite.sh <pasta> <fase> <pasta>/sinal-denso.wav 0540`.
- Régua: inalterada (adendos 1 a 8). Limites e leitura como em 27/11; o `FEED` da 1ª chamada ≤ 300 ms do Adendo 7 se lê como está escrito.
- Nada de som fora de 04h00 a 06h00, só sintético, nunca abrir/ler `~/Documents/Reco`, sem push/PR/instalador, editar texto só com Edit/Write, commit por pathspec.

## 02h41 (cron 1, sem som)

1. `date` entre 02h30 e 03h00; nenhum comando em primeiro plano pode atravessar as 04h00.
2. Com casa falsa: `python tools/test_captura_gil.py` e `python tools/carga_cpu.py` 3 vezes (rode em segundo plano, com arquivos de saída, e vigie com `Monitor`); compare com 27/11
   (corrida 3 com a carga atual: `stop_ms` 1842,5; zeros 0,03 s; calibragem 100%, 99%, 96%). Se algo piorou sem mudança de código, anote e siga.
3. Grave os números numa subseção «Madrugada de 28/11, 02h41» no roadmap das issues; commit por pathspec antes das 03h30.
4. Monte a pasta `noite28`, anote o md5 do config (`a6d87b12af863ceed9ad009380a3d426`; se mudou, veja a data do arquivo e explique), a memória livre, a tomada (`BatteryStatus` 2), o plano de energia e o volume de saída;
   avise as sessões pelo `ListAgents` (dev-9c, dev-55, dev-17, dev-dd e as `busy`).

## 04h02 (cron 2): a noite

Siga o roteiro de 27/11 (seção «04h02») com a ordem acima. No fim: avise as sessões, confira que não sobrou carga, escreva o «Resultado (28/11)» com as linhas cruas (inclusive `ALINHA`, `FEED`,
`IMPORTS`, `RELOGIO10MS` e as 12 amostras do `real30`) e a leitura pela F5-D9. **Passou tudo** → atualize o item «Reco #17» do `contigo.md` («passou; pode lançar e instalar a 0.3.3?», P), sem gerar instalador.
**Não passou** → é a última madrugada (teto): pare e relate, sem agendar outra. Em qualquer caso, **encerramento** (a noite de 28/11 é a última): diário `cerebro/pessoal/diario/<data>/<HHMM>-d2ed19d7-reco-noite.md`
+ `python cerebro/scripts/compilar_fragmentos.py raiz --escrever`, hub `cerebro/projetos/reco.md`, `## Resultado (<data hora>)` no FIM de `roadmap/2026-11-25-issue-17-noite-nova.md`, UM `SendMessage` à **dev-fc**,
`Segundo plano: nada aberto`, `python ~/.claude/skills/despachar/fechar_aba.py` por último; a mensagem final termina com `**Contigo:**` e a lista inteira.
