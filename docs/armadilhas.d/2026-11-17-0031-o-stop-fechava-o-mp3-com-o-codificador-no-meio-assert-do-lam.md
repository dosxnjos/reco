---
titulo: O stop() fechava o MP3 com o codificador no meio: assert do LAME
data: 2026-11-17
---
**Sintoma:** sob carga de GIL, a gravação morria no Parar com `Assertion failed: esv->header[...].write_timing >=
bs->totbit, ... bitstream.c` (processo sai com rc 3), às vezes falha de memória (rc 139) ou `EOFError` no fechamento.
Na rodada de 16/11 foram 2 mortes em 3 `--carga gil` (o LAME já reclamava de "Internal buffer inconsistency" antes).

**Causa:** o `_wind_down` espera o thread do codificador por 3 s; se estourar, o `stop()` chama `writer.close()` com o
`_pump` ainda dentro de `writer.feed()`. Dois threads no mesmo libmp3lame. O buffer de 1 s do A1 aumenta a cauda
que o codificador tem de engolir no fim, então o join estoura mais (`stop_ms` de 3.554 e 3.939 em 17/11).

**O que fazer:** `MP3Writer` herda de `captura.TravaEscrita`: `feed`, `close` e `discard` sob a mesma trava, e `feed`
depois do fechamento é descartado. Prova sem som em `tools/test_captura.py` (4 corridas em processo filho): com a
trava `falhas 0`; sem ela `falhas 4` (3 com rc 3). O `stop()` continua podendo passar de 500 ms sob carga; o que se
perde é só a cauda que chegou depois do fechamento, e o arquivo sai inteiro.
