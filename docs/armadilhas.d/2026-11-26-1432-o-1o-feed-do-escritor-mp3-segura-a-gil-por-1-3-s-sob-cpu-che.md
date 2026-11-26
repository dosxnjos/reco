---
titulo: O 1o feed do escritor MP3 segura a GIL por 1,3 s sob CPU cheia e para a captura por 3 s
data: 2026-11-26
---
**Sintoma:** com a carga `cpu` (CPU a ~95%), entre 10 e 14 s depois do `start()` a gravação ganhava zeros e avisos no
WASAPI nos dois canais (descontinuidades de 480 quadros): `glitches` 3 e 4 em 2 das 4 corridas `cpu` do depois de 26/11, e
nas corridas da madrugada de 26/11 e da noite de 25/11 uma pausa de ~3 s no mesmo ponto. A thread de 10 ms do próprio
processo parava junto (`RELOGIO10MS`: 1257 e 1251 ms, 1046 e 1256 ms): não era o dispositivo, era o processo inteiro.

**Causa:** o `_pump` retém o áudio ~10 s até o alinhamento (`estimar_offset`) e só depois o 1º `MP3Writer.feed` entrega o
atraso acumulado de uma vez. Esse 1º `feed` **inicializa o reamostrador e o codificador (PyAV/libmp3lame) com a GIL
presa**; sob CPU cheia isso levou ~1,3 s, duas vezes seguidas (`FEED` 2919 e 2702 ms nas corridas com 3 e 4 glitches; 460 e
1069 ms nas com 0). Com a GIL presa a captura (mic e sistema) não esvazia o buffer do WASAPI por ~3 s. Offline, sem som,
o atraso máximo de uma thread de 10 ms durante esse `feed` foi de 1,0 a 3,1 s (`bench_feed.py`: inteiro, em fatias de
0,25 s, com escritor descartável para aquecer o processo: nenhum resolve de forma consistente).

**O que fazer:** aquecer **a mesma instância** do escritor antes de haver threads de captura: `MP3Writer(...).aquecido()` em
`DualRecorder._new_writer` (passa 20 ms de silêncio pelo reamostrador e pelo codificador). Medido sem som: atraso máximo da
thread de 10 ms de 67 a 89 ms (nenhum acima de 150 ms) contra 813 a 1282 ms sem o conserto. Efeitos que ficam: o arquivo
ganha 20 ms de silêncio no começo (igual nos dois canais; `tools/test_encoder.py` § [5]) e `samples` não conta o
aquecimento (o «nada capturado» do `stop()` continua certo). Não mexer em `_feed` (o `pts` é contínuo). Aquecer um escritor
**descartável** não adianta: a inicialização custosa é por instância. A validação com som é da noite (régua F5-D9).
