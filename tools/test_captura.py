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
print(f"captura: falhas {falhas}")
sys.exit(1 if falhas else 0)
