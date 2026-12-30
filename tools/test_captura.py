"""Captura sem hardware (#17): buffer de 1 s (A1) e dreno da cauda ao parar (A1b).

    python tools/test_captura.py

Troca o `soundcard` do `reco` por um gravador falso que imita o WASAPI: pacotes de 480
quadros, um buffer circular do tamanho pedido em `blocksize` (o que passa dele
sobrescreve o mais velho, como no overrun), `record(numframes)` com sobra pendente,
`record(None)`, `flush()` e `_capture_available_frames()`. Roda os `_rec_mic`/`_rec_sys`
de verdade do `DualRecorder` e confere: o tamanho pedido, que uma parada de 300 a 500 ms
do thread nao perde amostra, que a cauda que sobrou no Parar entra no arquivo, que o
dreno respeita os tetos e nunca fabrica zeros, e que pausa e VU seguem iguais.
Contra o codigo de antes do #17 (`git archive`), reprova.
"""
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reco                                                        # noqa: E402

PACOTE = 480                     # 10 ms @48k, o periodo padrao do WASAPI aqui
falhas = 0


def ok(cond, msg):
    global falhas
    falhas += not cond
    print(("OK    " if cond else "FALHA ") + msg)


class Gravador:
    """WASAPI falso. Produz quadros numerados (o valor e o indice do quadro). Na
    chamada `parar_em` do `record`, aciona `ao_parar` e enfileira `atraso` quadros de
    uma vez (o thread ficou parado esse tempo); `parada_em`/`parada` fazem o mesmo no
    meio da gravacao. O que passa de `cap` quadros na fila se perde (overrun)."""

    def __init__(self, cap, canais, parar_em, ao_parar, atraso, parada_em=None, parada=0,
                 sem_fim=False, quebra=False):
        self.cap, self.canais, self.atraso = cap, canais, atraso
        self.parar_em, self.ao_parar = parar_em, ao_parar
        self.parada_em, self.parada = parada_em, parada
        self.sem_fim, self.quebra = sem_fim, quebra
        self.fila, self.pend = deque(), np.zeros((0, canais), np.float32)
        self.produzido = self.chamadas = self.perdido = 0
        self.fabricou = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def _produz(self, n):
        while n > 0:
            k = min(PACOTE, n)
            v = np.arange(self.produzido, self.produzido + k, dtype=np.float32)
            self.fila.append(np.repeat(v[:, None], self.canais, axis=1))
            self.produzido += k
            n -= k
        while sum(len(p) for p in self.fila) > self.cap:
            self.perdido += len(self.fila.popleft())

    def _capture_available_frames(self):
        if self.quebra:
            raise OSError("dispositivo sumiu")
        if self.sem_fim and not self.fila:
            self._produz(PACOTE)
        return len(self.fila[0]) if self.fila else 0

    def record(self, numframes=None):
        if numframes is None:
            if not self.fila:                     # o soundcard esperaria e fabricaria zeros
                self.fabricou = True
                return np.full((PACOTE, self.canais), -1, np.float32)
            out = np.concatenate([self.pend, self.fila.popleft()])
            self.pend = np.zeros((0, self.canais), np.float32)
            return out
        self.chamadas += 1
        partes, tem = [self.pend], len(self.pend)
        while tem < numframes:
            if not self.fila:
                self._produz(PACOTE)
            p = self.fila.popleft()
            partes.append(p)
            tem += len(p)
        tudo = np.concatenate(partes)
        out, self.pend = tudo[:numframes], tudo[numframes:]
        if self.chamadas == self.parada_em:
            self._produz(self.parada)
        if self.chamadas == self.parar_em:
            self.ao_parar()
            self._produz(self.atraso)
        return out

    def flush(self):
        out, self.pend = self.pend, np.zeros((0, self.canais), np.float32)
        return out


def gravar(canal, **kw):
    """Roda o `_rec_<canal>` de verdade com o gravador falso; devolve (amostras, falso,
    blocksize pedido, recorder)."""
    d = reco.DualRecorder()
    visto = {}

    class Disp:
        def recorder(self, samplerate, channels, blocksize):
            visto["bs"] = blocksize
            visto["g"] = Gravador(blocksize, channels, ao_parar=d._stop_ev.set, **kw)
            return visto["g"]
    sc_orig = reco.sc.get_microphone
    reco.sc.get_microphone = lambda *_a, **_k: Disp()
    try:
        chunks = []
        getattr(d, f"_rec_{canal}")("falso", chunks, threading.Lock())
    finally:
        reco.sc.get_microphone = sc_orig
    x = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    return x, visto["g"], visto["bs"], d


def continuo(x, g):
    return len(x) == g.produzido and bool(np.array_equal(x, np.arange(g.produzido, dtype=np.float32)))


for canal in ("mic", "sys"):
    x, g, bs, d = gravar(canal, parar_em=200, atraso=int(0.3 * 48000))
    ok(bs == 48000, f"{canal}: blocksize pedido ao WASAPI = 48000 quadros (1 s), veio {bs}")
    ok(continuo(x, g), f"{canal}: parada de 300 ms no Parar: {len(x)} de {g.produzido} "
       f"quadros no arquivo, {g.perdido} sobrescritos, sem buraco")
    ok(d._n_errors == 0, f"{canal}: nenhum erro de canal")

x, g, _, _ = gravar("mic", parar_em=400, atraso=0, parada_em=100, parada=int(0.5 * 48000))
ok(continuo(x, g), f"mic: parada de 500 ms no meio nao perde amostra ({g.perdido} perdidos)")

x, g, _, _ = gravar("mic", parar_em=50, atraso=0)
ok(not g.fabricou and continuo(x, g), "mic: buffer vazio no Parar: o dreno nao fabrica zeros "
   "e a sobra pendente do record() entra")

x, g, _, d = gravar("mic", parar_em=50, atraso=int(0.3 * 48000), quebra=True)
ok(d._n_errors == 0, "mic: dreno que falha nao vira erro de canal no Parar")

try:
    import captura
    t0 = time.perf_counter()
    gs = Gravador(48000, 1, parar_em=None, ao_parar=None, atraso=0, sem_fim=True)
    n = captura.drenar_cauda(gs, lambda _d: None)
    dt = time.perf_counter() - t0
    ok(dt < captura.DRENO_TETO_S + 0.1 and n <= captura.DRENO_TETO_BUFFERS * 48000 + PACOTE,
       f"dreno de um stream que nunca esvazia para nos tetos ({n} quadros, {dt * 1000:.0f} ms)")
except ImportError:
    ok(False, "modulo captura.py ausente")

d = reco.DualRecorder()
d._pause_ev.set()
niveis = []
d._on_level = lambda k, v: niveis.append((k, v))


class Disp1:
    def recorder(self, samplerate, channels, blocksize):
        self.g = Gravador(blocksize, channels, parar_em=30, ao_parar=d._stop_ev.set,
                          atraso=int(0.3 * 48000))
        return self.g


reco.sc.get_microphone, sc_orig = (lambda *_a, **_k: Disp1()), reco.sc.get_microphone
chunks = []
d._rec_mic("falso", chunks, threading.Lock())
ok(not chunks and not niveis, "pausa: le e descarta, inclusive a cauda; nada de VU")
d._pause_ev.clear()
d.mic_gain = 2.0
d._stop_ev.clear()
d._rec_mic("falso", chunks, threading.Lock())
reco.sc.get_microphone = sc_orig
b0 = chunks[0]
ok(niveis and niveis[0][0] == "mic"
   and abs(niveis[0][1] - 2.0 * float(np.sqrt(np.mean(b0 ** 2)))) < 1e-3 * niveis[0][1],
   "VU: rms do bloco vezes o ganho do canal, no canal certo")

# Trava do MP3 (17/11): o stop() fecha o arquivo quando o join de 3 s do codificador
# estoura, com o feed ainda no meio. Sem a trava: assert do LAME (rc 3), falha de memoria
# (rc 139) ou EOFError, 5 de 5 na noite de 17/11. Em processo filho, porque o assert mata.
CORRIDA = """
import sys, threading, time
import numpy as np
sys.path.insert(0, sys.argv[1]); import reco
w = reco.MP3Writer(sys.argv[2], 48000, 16000, 2, 96)
b = np.random.default_rng(1).standard_normal(96000).astype(np.float32) * 0.1
erros = []
def alimenta():
    try:
        for _ in range(200): w.feed(b, b)
    except Exception as e: erros.append(repr(e))
th = threading.Thread(target=alimenta); th.start(); time.sleep(0.3)
try: w.close()
except Exception as e: erros.append(repr(e))
th.join(); print("erros", erros)
"""
import subprocess                                                 # noqa: E402
import tempfile                                                   # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    for i in range(4):
        p = subprocess.run([sys.executable, "-c", CORRIDA, str(Path(reco.__file__).parent),
                            str(Path(tmp) / f"c{i}.mp3")], capture_output=True, text=True,
                           timeout=180)
        ok(p.returncode == 0 and "erros []" in p.stdout,
           f"fechar com o feed no meio ({i + 1}/4): rc={p.returncode} {p.stdout.strip()[-60:]}")
# A2 (17/11): a contagem do canal presa ao horario de cada pacote (captura.Relogio). WASAPI de
# mentira com tempo simulado: pacotes de 480 quadros, cada um com o horario do 1o quadro e com
# o proprio numero como valor, entregues na hora que o cenario manda. Confere que, ao fim, a
# contagem bate com o relogio e que cada amostra depois do incidente esta na posicao certa.
import soundcard.mediafoundation as _mf                            # noqa: E402

import captura                                                     # noqa: E402

MS = 1_000_000


class Wasapi:
    def __init__(self, entregas, escala=1.0):
        self.samplerate, self.channelmap, self.deviceperiod = 48000, [0], (0.01, 0.003)
        self._pending_chunk, self._is_first_frame = np.zeros(0, np.float32), True
        self.t, self.fila, self.agenda = 0, deque(), deque(sorted(entregas))
        self.escala = escala                     # relogio da placa contra o QPC (deriva)

    def avanca(self, s):
        self.t += max(int(s * 1e9), 1)

    def _capture_available_frames(self):
        while self.agenda and self.agenda[0][0] <= self.t:
            _, i = self.agenda.popleft()
            self.fila.append((np.full(PACOTE, float(i), np.float32), int(i * 10 * MS * self.escala)))
        return PACOTE if self.fila else 0

    def pacote(self, _r):
        return self.fila.popleft()


class WasapiMarcado(Wasapi):
    """Como o `_pacote` real: a cada pacote diz se veio com a marca DATA_DISCONTINUITY (`_descontinuo`)."""
    marcas = ()

    def pacote(self, r):
        chunk, qpc = super().pacote(r)
        self._descontinuo = int(chunk[0]) in self.marcas
        return chunk, qpc


def cenario(entregas, ate_s, parar=None, escala=1.0, classe=Wasapi):
    w = classe(entregas, escala)
    rel = captura.Relogio(w, parar, pacote=w.pacote, agora=lambda: w.t, dormir=w.avanca)
    w._record_chunk = rel
    out = []
    while w.t < ate_s * 1e9:
        out.append(_mf._Recorder.record(w, 1024)[:, 0])
    return np.concatenate(out), rel


def normal(i):                                   # pacote i capturado em i*10 ms, entregue 10 ms depois
    return ((i + 1) * 10 * MS, i)


def atrasado(n, de, ate_ms):
    """Pacotes de `de` em diante presos ate `ate_ms`; em ordem, como o WASAPI entrega."""
    return [((i + 1) * 10 * MS, i) if i < de else (max((i + 1) * 10, ate_ms) * MS, i)
            for i in range(n)]


def no_lugar(x, de_s, ate_s):
    """Amostras de `de_s` a `ate_s` com o valor do pacote daquele instante."""
    a, b = int(de_s * 48000), min(int(ate_s * 48000), len(x))
    esperado = np.arange(a, b) // PACOTE
    return b > a and bool(np.all(x[a:b] == esperado))


# 1) normal: nada inventado, nada cortado
x, rel = cenario([normal(i) for i in range(600)], 5.5)
ok(rel.inventados == 0 and rel.cortados == 0 and no_lugar(x, 0, 5.4),
   f"A2 normal: nada inventado nem cortado ({rel.inventados}/{rel.cortados})")
ok(rel.lag_max_ns < 30 * MS and not rel.eventos,
   f"A2 normal: o pacote chega em {rel.lag_max_ns / MS:.1f} ms e nao ha evento de zeros")
# 2) atraso de 1,5 s (o caso da noite): pacotes de 1,0 a 2,5 s chegam todos em 2,6 s; abaixo do
# SILENCIO_S nada se inventa, e nada se perde
ent = atrasado(600, 100, 2600)
x, rel = cenario(ent, 5.5)
ok(no_lugar(x, 0, 5.4) and rel.inventados == 0 and rel.cortados == 0,
   f"A2 atraso de 1,5 s: tudo no lugar, nada inventado nem cortado ({rel.inventados}/{rel.cortados})")
ok(1.55e9 <= rel.lag_max_ns <= 1.7e9,       # o 1o pacote preso e o de 1,0 s, entregue em 2,6 s
   f"A2 atraso de 1,5 s: lag_max_ms mede o leitor atrasado ({rel.lag_max_ns / MS:.0f} ms)")
# 2b) atraso de 3 s (acima do SILENCIO_S): zeros inventados, e o que chega atrasado e ja foi coberto
# por eles sai; depois do atraso, cada amostra no lugar e o total bate com o relogio
ent3 = atrasado(800, 100, 4100)
x, rel = cenario(ent3, 7.5)
ok(no_lugar(x, 4.2, 7.4) and abs(len(x) - 7.5 * 48000) < 0.3 * 48000 and rel.cortados > 0,
   f"A2 atraso de 3 s: total {len(x) / 48000:.2f} s em 7,5 s, resto no lugar "
   f"(inventados {rel.inventados}, cortados {rel.cortados})")
ok(rel.esperas > 0 and rel.buracos == 0 and rel.inventados == rel.esperas
   and any(e[1] == "espera" for e in rel.eventos),
   f"A2 atraso de 3 s: os zeros sao todos de espera, nenhum de buraco ({rel.esperas}/{rel.buracos}), "
   f"eventos {rel.eventos}")
# 2c) deriva de +-100 ppm entre o relogio da placa e o QPC, 10 min: nenhum corte nem enxerto
for _esc in (1 - 1e-4, 1 + 1e-4):
    _ent = [(int((i + 1) * 10 * MS * _esc), i) for i in range(60_500)]   # o stream segue depois dos 600 s
    x, rel = cenario(_ent, 600.0, escala=_esc)
    ok(rel.inventados == 0 and rel.cortados == 0,
       f"A2 deriva {(_esc - 1) * 1e6:+.0f} ppm em 10 min: nada inventado nem cortado "
       f"({rel.inventados}/{rel.cortados})")
# 3) silencio de verdade (loopback mudo): nenhum pacote de 1,0 a 4,0 s
x, rel = cenario([normal(i) for i in range(600) if not 100 <= i < 400], 5.5)
ok(no_lugar(x, 4.1, 5.4) and not np.any(x[int(1.05 * 48000):int(3.9 * 48000)]),
   f"A2 silencio: zeros no buraco e o resto no lugar (inventados {rel.inventados})")
# 3 s sem pacote: 2 s de espera viram zeros inventados (menos a folga) e o resto do buraco entra
# como buraco quando o pacote seguinte chega; as duas partes somam o buraco inteiro
ok(rel.esperas > 0 and rel.buracos > 0 and abs(rel.inventados - 3 * 48000) <= 0.05 * 48000
   and rel.inventados == rel.esperas + rel.buracos,
   f"A2 silencio: buraco de 3 s = {rel.esperas / 48000:.2f} s de espera + {rel.buracos / 48000:.2f} s de buraco")
# 4) pacote perdido (overrun): 100 ms que nunca chegam
x, rel = cenario([normal(i) for i in range(600) if not 100 <= i < 110], 5.5)
ok(no_lugar(x, 1.15, 5.4), f"A2 perda: o que vem depois do buraco fica no lugar ({rel.inventados})")
ok(rel.esperas == 0 and abs(rel.buracos - 4800) <= 48 and ("buraco", 0.1) in [(e[1], e[2]) for e in rel.eventos],
   f"A2 perda de 100 ms: so buraco, nenhuma espera ({rel.buracos}/{rel.esperas}), eventos {rel.eventos}")
# 5) controle: o comportamento do soundcard (zeros depois de 40 ms, sem acertar pelo horario)
_orig = (captura.SILENCIO_S, captura.Relogio._acertar)
captura.SILENCIO_S = 0.04
captura.Relogio._acertar = lambda self, chunk, qpc: (setattr(self, "emitidos", self.emitidos + len(chunk)) or chunk)
x, rel = cenario(ent, 5.5)
captura.SILENCIO_S, captura.Relogio._acertar = _orig
ok(not no_lugar(x, 2.7, 5.4), f"A2 controle: sem o horario, o atraso desloca o resto ({len(x) / 48000:.2f} s)")
# 6) no Parar, com o loopback mudo, o record() volta logo (nao espera o SILENCIO_S)
_p = threading.Event()
_p.set()
w = Wasapi([])
rel = captura.Relogio(w, _p, pacote=w.pacote, agora=lambda: w.t, dormir=w.avanca)
w._record_chunk = rel
_mf._Recorder.record(w, 1024)
ok(w.t < 0.1e9, f"A2 parar: record() volta em {w.t / 1e6:.1f} ms simulados com o canal mudo")
# 7) avisos de descontinuidade (diagnostico do `glitches`, 25/11): o Relogio anota hora, tamanho do pacote e
# o salto que viu nele. Marca no pacote 30 (sem buraco) e no 110 (o primeiro depois dos 100 ms que nao vieram):
# a 1a e uma marca sem buraco, a 2a vem com um buraco de 100 ms; sem marca nenhuma, nada se anota.
WasapiMarcado.marcas = {30, 110}
x, rel = cenario([normal(i) for i in range(600) if not 100 <= i < 110], 5.5, classe=WasapiMarcado)
ok(rel.n_descont == 2 and len(rel.descont) == 2, f"A2 avisos: 2 marcas anotadas ({rel.n_descont}): {rel.descont}")
ok(rel.descont[0][1] == PACOTE and rel.descont[0][2] == 0 and abs(rel.descont[0][0] - 0.3) <= 0.1,
   f"A2 avisos: marca em 0,3 s sem buraco (hora, quadros, salto): {rel.descont[0]}")
ok(abs(rel.descont[1][2] - 100) <= 2 and abs(rel.descont[1][0] - 1.1) <= 0.1,
   f"A2 avisos: a marca depois da perda de 100 ms traz o salto de ~100 ms: {rel.descont[1]}")
WasapiMarcado.marcas = ()
x, rel = cenario([normal(i) for i in range(600)], 5.5, classe=WasapiMarcado)
ok(rel.n_descont == 0 and not rel.descont, "A2 avisos: sem marca nenhuma, nada anotado")
x, rel = cenario([normal(i) for i in range(600)], 5.5)
ok(rel.n_descont == 0, "A2 avisos: WASAPI sem o atributo (fake antigo) nao quebra o Relogio")
# 8) pacote sem horario (TIMESTAMP_ERROR) seguido de silencio longo: os zeros inventados no silencio nao podem
# virar corte no audio real que vem depois (achado da revisao do reco#40)
class WasapiSemHora(Wasapi):
    def pacote(self, r):
        chunk, qpc = super().pacote(r)
        return chunk, None if int(chunk[0]) == 99 else qpc


x, rel = cenario([normal(i) for i in range(1100) if not 100 <= i < 1000], 10.9, classe=WasapiSemHora)
ok(rel.cortados == 0, f"A2 sem horario antes do silencio: nada de audio real cortado ({rel.cortados})")
# 9) leitor preso dentro do sono (maquina carregada) com o audio ja no buffer: le o que chegou, nao inventa por cima
ent = [normal(i) for i in range(10)] + [(2400 * MS, i) for i in range(150, 230)]
w = Wasapi(ent)
rel = captura.Relogio(w, None, pacote=w.pacote, agora=lambda: w.t,
                      dormir=lambda s: w.avanca(2.4 if 2.0e9 < w.t < 2.4e9 else s))
w._record_chunk = rel
while w.t < 2.45e9:
    _mf._Recorder.record(w, 1024)
ok(rel.cortados == 0 and rel.esperas == 0,
   f"A2 sono esticado com audio no buffer: nada inventado nem cortado ({rel.esperas}/{rel.cortados})")
print(f"captura: falhas {falhas}")
sys.exit(1 if falhas else 0)
