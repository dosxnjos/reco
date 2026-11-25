---
titulo: Com outro thread Python no processo o gravador perde a gravação inteira: o intervalo de troca da GIL de 5 ms
data: 2026-11-25
---
**Sintoma:** no D1 do #17 (`tools/test_gravacao_sob_carga.py --carga gil`), o canal do sistema saía com 43 a 122 s de zeros
em 180 s e 4 a 6 s mais curto que o do mic, o `stop()` levava 4 a 56 s e, nas noites de 16 a 18/11, 3 de 3 corridas
`gil` do ramo antigo perderam a gravação inteira (`NoAudioCaptured`, ou o assert do LAME). Com carga em processos
(`cpu`) nada disso aparecia.

**Causa:** dois efeitos de uma só origem, a GIL do Python com intervalo de troca de 5 ms.
1. *No gravador.* Cada retomada de um thread depois de uma chamada externa (cffi do WASAPI, numpy, libmp3lame) espera
   até o intervalo de troca quando outro thread Python está em trabalho. O leitor, o `_pump` e o codificador fazem
   dezenas dessas retomadas por pacote de 10 ms e deixam de acompanhar o tempo real: o WASAPI descarta o que passa do
   buffer de 1 s (viram zeros no `Relogio`), o codificador fica para trás e o `stop()` desiste do que falta depois de 3 s
   (`NoAudioCaptured`). Medido **sem som** (`tools/test_captura_gil.py`, `DualRecorder` inteiro sobre um WASAPI falso em
   tempo real, 30 s, um thread de carga): intervalo de 5 ms, 2 ms e 1 ms → 9 a 13 s de zeros no mic, 28 s no sistema, MP3
   perdido, `stop()` em 3,4 s; 0,5 ms e 0,25 ms (1 ou 3 threads de carga) → MP3 de 30,0 s, zeros ≤ 0,02 s, `stop()` em
   40 a 80 ms.
2. *Na ferramenta.* O som da fala tocava pelo `soundcard` **no mesmo processo** da carga. O player (buffer de 42 ms,
   laço de consulta) ficava sem a GIL e dava underrun (render falso em tempo real, 30 s: 232 underruns e 3,2 s de
   silêncio com 2 leitores e a carga, 26 só com a carga, 1 sem carga). O loopback gravava o buraco do próprio player, e
   o canal do sistema saía com zeros que não eram defeito do gravador. Esta parte vale como explicação do sintoma do
   sistema; ela **não foi vista em hardware** (a noite de 25/11 confere pelos contadores `buraco_s`, `espera_s` e
   `lag_max_ms`).

**O que fazer:** `captura.gil_curto()` (0,25 ms, chamado pelo `ler_canal`) e `gil_normal()` (no `close`/`discard` do
arquivo). Carga que disputa a GIL se faz num thread do processo do gravador, e **o som da medição toca num processo à
parte** (`tools/toca_processo.py`). Ao ler um `D1` com zeros no sistema, separar `buraco_s` (salto de horário entre
pacotes: silêncio ou o WASAPI descartou) de `espera_s` (2 s sem pacote) e olhar o `lag_max_ms`: leitor preso mostra
atraso de leitura de centenas de ms ou mais; zero com `lag_max_ms` baixo é silêncio que chegou de verdade. Não
confundir com a armadilha de 17/11 (zeros que o `soundcard` inventa pelo relógio): aquela é do `_record_chunk` original.
