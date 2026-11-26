# #17 do Reco: roteiro da madrugada de 27/11 (2ª de no máximo 3; a última é 28/11)

Para o executor que nunca viu a conversa: a aba `dev-f3` (sessão d2ed19d7, aberta pela dev-2f para
`roadmap/2026-11-25-issue-17-noite-nova.md`) agenda por `CronCreate` os dois horários abaixo. Leia antes o roteiro de 26/11
(`roadmap/2026-11-26-issue-17-roteiro-da-madrugada.md`, é o mesmo passo a passo), o «Resultado (26/11)» e o «Adendo 6» do roadmap
`2026-11-16-issues-17-21-22-34.md`. **O que muda de 26/11 para 27/11:**

- Pasta de trabalho: `C:/Users/GABRIE~1/AppData/Local/Temp/claude/c237366b8a8ea80b/d2ed19d7-e751-4b1c-a08a-649c1ea2101a/scratchpad/noite27`
  (monte com `bash tools/noite17/preparar.sh <pasta>` da cópia `C:\Dev\reco\.claude\worktrees\issues-reco`; a ferramenta do topo do ramo
  vai para `base/tools/` e o `diag_relogio.py` novo, com `ALINHA`, vem do topo do ramo).
- **Ordem da noite:** fumaça (`sinal`), `rodadas`, `repouso`, e **depois** `diag` (2 corridas `cpu` do depois só com os 14
  soltos, sem os presos, `RECO_CARGA_SEM_PRESOS=1`; só se a hora for < 05h40; `noite.sh` já recusa depois do limite). `diag` é
  diagnóstico, não entra no veredito (Adendo 6). Rode: `bash <pasta>/noite.sh <pasta> diag <pasta>/sinal-denso.wav 0540`.
- **Novo em 26/11 de tarde (Adendo 7):** a causa da pausa foi achada (o 1º `MP3Writer.feed` segura a GIL) e o `dep` agora leva o
  conserto `aquecido()`. Monte `dep` do topo do ramo **com o commit do conserto** e a `base` como antes (o commit de `base.commit`).
  Leia com a regra do Adendo 7, item 4: (a) `FEED` da 1ª chamada ≤ 300 ms e `glitches=0` nas 5 `cpu` e 3 `gil` do `dep`; (b) `FEED`
  ainda acima de 1 s; (c) rode também `bash <pasta>/noite.sh <pasta> real30 <pasta>/sinal-denso.wav 0540` (nada toca; `dep` e `base`
  alternados) para o `-0,34 s`. **Se o conserto resolver e a régua F5-D9 passar inteira, não gaste a madrugada de 28/11:** apague os dois
  crons de 28/11 se existirem, e siga ao encerramento. Se algo da régua reprovar por outro motivo, 28/11 é a última.
- Limites e leitura: iguais aos de 26/11 (régua F5-D9, adendos 1 a 5; o Adendo 6 só acrescenta as linhas `ALINHA`, `FEED`,
  `IMPORTS`, `RELOGIO10MS` e a fase `diag`).
- Na leitura, compare em cada corrida `cpu` do depois o instante do `descont` com `ALINHA`, `FEED` e `RELOGIO10MS` (a thread de
  10 ms parou junto?) e aplique a regra do Adendo 6, item 4, como «vale (a) / vale (b) / nenhuma».
- Nada de som fora de 04h00 a 06h00, só sintético, nunca abrir/ler `~/Documents/Reco`, sem push/PR/instalador, editar texto só com
  Edit/Write, commit por pathspec.

## 02h41 (cron 1, sem som)

1. `date` entre 02h30 e 03h00; nenhum comando em primeiro plano pode atravessar as 04h00.
2. Com casa falsa: `python tools/test_captura_gil.py` e `python tools/carga_cpu.py` 3 vezes; compare com 26/11 (corrida 3: zeros
   0,05 s; `stop_ms` 7505 com a carga atual). Se algo piorou sem mudança de código, anote e siga.
3. Grave os números numa subseção «Madrugada de 27/11, 02h41» no roadmap das issues; commit por pathspec antes das 03h30.
4. Monte a pasta `noite27`, anote o md5 do config (`c63336c0979737d2a326513cfbed61f6`), a memória livre, a tomada
   (`BatteryStatus` 2) e o plano de energia; avise as sessões pelo `ListAgents` (dev-9c e as `busy`).

## 04h02 (cron 2): a noite

Siga a seção «04h01» do roteiro de 26/11 com a ordem acima. No fim: avise as sessões, confira que não sobrou carga, escreva o
«Resultado (27/11)» com as linhas cruas (inclusive `ALINHA`), a classificação dos avisos e a regra do Adendo 6. Passou tudo →
atualize o item «Reco #17» do `contigo.md` («passou; pode lançar e instalar a 0.3.3?», P), sem gerar instalador. Não passou → Parte A
de 28/11 conforme o Adendo 6, item 3 (ou pare e relate se a mesma falha não tiver o que mudar). Encerramento só quando a noite de 28/11
acabar ou o teto passar: diário, hub `cerebro/projetos/reco.md`, `## Resultado` no fim do pedido, UM `SendMessage` à dev-2f e
`fechar_aba.py` por último.
