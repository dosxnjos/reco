---
titulo: O player da medição nascia depois do Gravar: o canal do sistema saía com 0,15 a 1 s de zeros no começo
data: 2026-11-25
---
**Sintoma:** na noite de 25/11 (`tools/test_gravacao_sob_carga.py`, som num processo à parte) todas as 14 corridas do depois
tiveram exatamente um buraco no canal do sistema entre 0,2 e 1,1 s do início (`buraco_s` 0,15 a 1,03) e nenhum depois; a
fumaça (0,76 s) e uma `--sem-dreno` (0,77 s) passaram de 1% de 60 s e reprovaram o adendo 3(a). O mic não tinha buraco.
`glitch_sys` ≥ 1 nas 14 (em 18/11, com o player no mesmo processo, era 0 em 6 de 11 sem `gil`).

**Causa:** o loopback do WASAPI não entrega pacote enquanto nada toca, e o `toca_processo` criava o filho **depois** do
`start()`: spawn do Python, `import numpy` e `soundcard`, abrir a saída. Medido de dia, sem som (tudo menos abrir a
saída): 0,35 a 0,8 s com a máquina livre e 1,2 a 2,3 s sob a carga `cpu` de antes. É silêncio verdadeiro,
não perda do gravador: o sinal em si começa em 5 ms (`gera_sinal.py`: 1ª amostra acima de 0,001 em 5,1 ms, de 0,05 em
33 ms) e o atraso do loopback é de 24 a 154 ms (`lag_max_ms`). Com mais de `SILENCIO_S` (2 s) o `Relogio` passaria a
inventar zeros por espera.

**O que fazer:** abrir o player ANTES do `start()` (`toca_processo.Player`, que espera o `pronto`), tocar zeros de 21 ms
desde que abre (a saída não morre de fome e o loopback já roda) e mandar `go` logo depois do `start()`; do `go` ao 1º
bloco do sinal, 5 a 13 ms medidos com dispositivo falso sob a carga `cpu`. O filho sobe a própria prioridade para ACIMA do
normal (nunca a do gravador): sob a carga `cpu` sem isso o pior bloco atrasou 13, 46, 37 e 42 ms (o buffer é de 43 ms: no
limite do underrun), com ela 4, 1, 1 e 1 ms.
`tools/noite17/medir_player.py <carga>` refaz a medição, sem som. A confirmação em hardware é a noite: `buraco_s` do sistema
e o `descont=[(segundo, quadros, salto_ms)]` de cada aviso, impressos pelo `diag_relogio.py`.
