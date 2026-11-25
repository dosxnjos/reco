"""Captura sob disputa de GIL, sem hardware e sem som (#17, A3, 25/11/2026).

    python tools/test_captura_gil.py [segundos]        (padrao 30; roda 2 corridas em tempo real)

Roda o `DualRecorder` INTEIRO (leitores, `Relogio`, `_pump`, codificador, `MP3Writer`) sobre um WASAPI
falso em tempo real (pacotes de 10 ms, buffer de 1 s que sobrescreve o que passa dele) e, no mesmo
processo, um thread em Python puro que disputa a GIL (a carga `gil` de `test_gravacao_sob_carga.py`).
Cada chamada "ao dispositivo" do falso e uma chamada externa que solta a GIL (`GetTickCount64`), como
o cffi do WASAPI.

Com o intervalo de troca padrao (5 ms) o gravador nao acompanha o tempo real: zeros de varios segundos
no mic, codificador atrasado e `stop()` que perde a gravacao inteira (`NoAudioCaptured`). Com
`captura.gil_curto()` (0,25 ms) sai o arquivo inteiro. A 1a corrida desliga o conserto (controle
negativo: o teste so vale se ela reproduz o defeito; se nao reproduzir, avisa e nao conta a favor); a
2a usa o conserto e confere: duracao do MP3, `stop()` rapido, zeros do `Relogio`, os dois canais com o
mesmo tamanho e o intervalo de troca devolvido ao fechar o arquivo.
Usa casa falsa (nao toca ~/.reco_config.json) e so Windows (ctypes.windll).
"""
import ctypes
import os
import shutil
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

HOME = tempfile.mkdtemp(prefix="reco_gil_home_")
os.environ["USERPROFILE"] = os.environ["HOME"] = HOME
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np                                                 # noqa: E402
import soundcard.mediafoundation as mf                             # noqa: E402

import captura                                                     # noqa: E402
import reco                                                        # noqa: E402

SEG = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
PACOTE, NS = 480, time.perf_counter_ns
EXTERNA = ctypes.windll.kernel32.GetTickCount64      # chamada externa que solta a GIL, como o cffi
falhas = 0


def ok(cond, msg):
    global falhas
    falhas += not cond
    print(("OK    " if cond else "FALHA ") + msg)


class Wasapi:
    """Um canal de captura: o pacote i fica pronto em t0 + i*10 ms; a fila guarda 1 s."""

    def __init__(self, canais, t0):
        self.samplerate, self.channelmap, self.deviceperiod = 48000, list(range(canais)), (0.01, 0.003)
        self._pending_chunk, self._is_first_frame = np.zeros(0, np.float32), True
        self.canais, self.t0, self.lido = canais, t0, 0
        self.rng = np.random.default_rng(canais)
        self.record = types.MethodType(mf._Recorder.record, self)
        self.flush = types.MethodType(mf._Recorder.flush, self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def _fila(self):
        prontos = (NS() - self.t0) // 10_000_000
        if prontos - self.lido > 100:                    # buffer de 1 s: o mais velho se perde
            self.lido = prontos - 100
        return prontos - self.lido

    def _capture_available_frames(self):
        EXTERNA()
        return PACOTE if self._fila() > 0 else 0

    def pacote(self, _r):
        EXTERNA()
        EXTERNA()
        i, self.lido = self.lido, self.lido + 1
        return (self.rng.standard_normal(PACOTE * self.canais) * 0.05).astype(np.float32), \
            self.t0 + i * 10_000_000


def queima(parar):
    while not parar.is_set():
        sum(i * i for i in range(5000))


def corrida(consertado, carga=1):
    """Grava SEG s sobre o WASAPI falso com `carga` threads disputando a GIL."""
    sys.setswitchinterval(0.005)
    antes = sys.getswitchinterval()
    original = captura.gil_curto
    if not consertado:
        captura.gil_curto = lambda: None
    t0 = NS() + 50_000_000
    canais = {False: Wasapi(1, t0), True: Wasapi(2, t0)}
    relogios, init = [], captura.Relogio.__init__

    class Disp:
        def __init__(self, w):
            self.w = w

        def recorder(self, samplerate, channels, blocksize):
            return self.w

    def novo(self, r, parar=None, **_k):
        init(self, r, parar, pacote=lambda rr: rr.pacote(rr))
        relogios.append((len(r.channelmap), self))

    sc_orig = reco.sc.get_microphone
    reco.sc.get_microphone = lambda _id, include_loopback=False: Disp(canais[bool(include_loopback)])
    captura.Relogio.__init__ = novo

    class Contado(reco.DualRecorder):
        n_mic = n_sys = 0

        def _drain_chunks(self):
            m, s = super()._drain_chunks()
            self.n_mic += sum(len(x) for x in m)
            self.n_sys += sum(len(x) for x in s)
            return m, s

    r, fim, mp3 = Contado(), threading.Event(), None
    try:
        for _ in range(carga):
            threading.Thread(target=queima, args=(fim,), daemon=True).start()
        r.start("m", "s", on_level=None, on_error=lambda k, m: print("  [erro]", k, m),
                out_sr=16000, out_channels=2, bitrate=96, out_dir=Path(HOME) / "mp3")
        time.sleep(SEG)
        ts = time.perf_counter()
        try:
            caminho = r.stop()
        except reco.NoAudioCaptured:
            caminho = None
        stop_ms = (time.perf_counter() - ts) * 1000
        if caminho is not None:
            import av
            with av.open(str(caminho)) as c:
                mp3 = c.duration / 1e6
    finally:
        fim.set()
        captura.gil_curto = original
        captura.Relogio.__init__ = init
        reco.sc.get_microphone = sc_orig
    inv = {c: x.inventados / 48000 for c, x in relogios}
    depois = sys.getswitchinterval()
    sys.setswitchinterval(0.005)
    return {"stop_ms": stop_ms, "mp3": mp3, "inv_mic": inv.get(1), "inv_sys": inv.get(2),
            "deficit_ms": (r.n_sys - r.n_mic) / 48, "n_mic": r.n_mic / 48000, "antes": antes, "depois": depois}


print(f"corrida 1/2: SEM o conserto (controle), {SEG:.0f} s, 1 thread disputando a GIL")
c = corrida(False)
print("  ", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in c.items()})
reproduziu = (c["mp3"] is None or abs(c["mp3"] - SEG) > 2 or c["stop_ms"] > 1000
              or (c["inv_mic"] or 0) > 1.0 or (c["inv_sys"] or 0) > 1.0)
if reproduziu:
    ok(True, "controle: sem o conserto o defeito aparece (mp3 perdido, ou curto, ou stop lento, ou zeros)")
else:
    print("AVISO controle nao reproduziu o defeito nesta maquina: a prova abaixo vale menos")

print(f"corrida 2/2: COM o conserto (gil_curto), {SEG:.0f} s, 1 thread disputando a GIL")
c = corrida(True)
print("  ", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in c.items()})
ok(c["mp3"] is not None and abs(c["mp3"] - SEG) < 0.5, f"o MP3 tem a duracao gravada ({c['mp3']} s de {SEG:.0f})")
ok(c["stop_ms"] < 500, f"o stop() volta rapido ({c['stop_ms']:.0f} ms)")
ok((c["inv_mic"] or 9) <= 0.1 and (c["inv_sys"] or 9) <= 0.1,
   f"zeros do Relogio <= 0,1 s por canal (mic {c['inv_mic']}, sys {c['inv_sys']})")
ok(abs(c["deficit_ms"]) < 50, f"os dois canais com o mesmo tamanho ({c['deficit_ms']:+.0f} ms)")
ok(c["depois"] == c["antes"] == 0.005, f"o intervalo de troca volta ao padrao no close ({c['depois']})")

captura.gil_normal()
ok(sys.getswitchinterval() == 0.005, "gil_normal sem gil_curto antes nao muda nada")
captura.gil_curto()
captura.gil_curto()
ok(sys.getswitchinterval() == captura.GIL_TROCA_S, "gil_curto baixa o intervalo, e a 2a chamada nao troca o guardado")
captura.gil_normal()
ok(sys.getswitchinterval() == 0.005, "gil_normal devolve o de antes")
shutil.rmtree(HOME, ignore_errors=True)
print(f"captura sob GIL: falhas {falhas}")
sys.exit(1 if falhas else 0)
