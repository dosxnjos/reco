---
titulo: Sob carga o soundcard inventa zeros que o áudio real depois repete: o déficit de +80 s não é mic perdido
data: 2026-11-17
---
**Sintoma:** no D1 do #17 (`tools/test_gravacao_sob_carga.py --carga cpu`), o `deficit_mic_ms` chegou a +80 s numa
gravação de 180 s com `glitch_mic=0`, e a correlação entre os canais caiu para 0 janelas confiáveis.

**Causa:** o caminho de zeros pelo relógio do `_record_chunk` (legado-020) dispara **nos dois canais** quando a
máquina está sob carga, e o pacote real chega depois mesmo assim: o canal fica com mais amostras que o relógio.
Medido em 17/11 com log por leitura (`diag.py` no scratchpad, que envolve `_record_chunk` e `_capture_buffer`), 180 s
com 14 processos em laço:
- código com A1: mic com 178,7 s reais e 48,2 s inventados; sistema com 177,6 s reais e 126,0 s inventados. O
  "déficit" (77 s) é a diferença de zeros inventados, não mic perdido;
- código antigo: mic com 141,0 s reais e 47,5 s inventados; sistema com 75,7 e 133,1. Aqui também há perda real (2.333
  descontinuidades no mic).

`correção:` a legado-020 diz que só o loopback entra nesse caminho; sob carga o mic entra também.

**O que fazer:** não ler o `deficit_mic_ms` como áudio perdido. Contar reais e inventados por canal antes de concluir.
Numa corrida `cpu`, o A1 tirou a perda real (descontinuidades de 2.333 para 3; sob `gil` o mic ainda teve 33 e o
sistema 1.018, sem explicação provada). Conserto em teste (A2, 17/11): `captura.Relogio` lê o horário QPC de cada
pacote (o `soundcard` passa NULL no `GetBuffer`) e prende a contagem a ele; prova sem som em `tools/test_captura.py`
§ A2, falta a prova em hardware. Os zeros inventados eram outro defeito, que fica para um
conserto à parte (e, enquanto ele existir, o D1 com `--carga cpu` sai INCONCLUSIVO por construção). Números crus:
`roadmap/2026-11-16-issues-17-21-22-34.md`, seção da noite de 16/11.
