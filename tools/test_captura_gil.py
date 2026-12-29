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
Depois, a carga parada (20 s, o thread do mic dorme 300 ms 0,1 s antes do Parar, sem carga de GIL), com
e sem dreno: o `deficit_mic_ms` fica perto de -(a parte da parada que cai depois do Parar), e o
`deficit_corrigido` (deficit + essa cauda) perto de 0 com dreno e >= 200 ms sem dreno (adendo 4 do
roadmap 2026-11-16-issues-17-21-22-34).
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

_nums = [a for a in sys.argv[1:] if not a.startswith("--")]
SEG = float(_nums[0]) if _nums else 30.0
EXTRAS = "--extras" in sys.argv       # varredura do intervalo de troca e o player falso (~7 min, so imprime)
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


def parar(r):
    """`stop()` do gravador: (ms que levou, duracao do MP3 em s ou None se a gravacao se perdeu)."""
    ts = time.perf_counter()
    try:
        caminho = r.stop()
    except reco.NoAudioCaptured:
        caminho = None
    ms = (time.perf_counter() - ts) * 1000
    if caminho is None:
        return ms, None
    import av
    with av.open(str(caminho)) as c:
        return ms, c.duration / 1e6


def corrida(consertado, carga=1, seg=None, on_level=None, sem_dreno=False, t0_ref=None):
    """Grava `seg` (padrao SEG) s sobre o WASAPI falso com `carga` threads disputando a GIL.
    `on_level` e `t0_ref` ([None], preenchido logo apos o start) servem a carga parada; `sem_dreno`
    liga o controle negativo do A1b."""
    sys.setswitchinterval(0.005)
    antes = sys.getswitchinterval()
    original, dreno = captura.gil_curto, captura.drenar_cauda
    if not consertado:
        captura.gil_curto = lambda: None
    if sem_dreno:
        captura.drenar_cauda = lambda *_a, **_k: 0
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
        r.start("m", "s", on_level=on_level, on_error=lambda k, m: print("  [erro]", k, m),
                out_sr=16000, out_channels=2, bitrate=96, out_dir=Path(HOME) / "mp3")
        if t0_ref is not None:
            t0_ref[0] = time.perf_counter()
        time.sleep(seg or SEG)
        parar_s = time.perf_counter() - (t0_ref or [0.0])[0]
        stop_ms, mp3 = parar(r)
    finally:
        fim.set()
        captura.gil_curto, captura.drenar_cauda = original, dreno
        captura.Relogio.__init__ = init
        reco.sc.get_microphone = sc_orig
    inv = {c: x.inventados / 48000 for c, x in relogios}
    depois = sys.getswitchinterval()
    sys.setswitchinterval(0.005)
    return {"stop_ms": stop_ms, "mp3": mp3, "inv_mic": inv.get(1), "inv_sys": inv.get(2),
            "deficit_ms": (r.n_sys - r.n_mic) / 48, "n_mic": r.n_mic / 48000, "antes": antes, "depois": depois,
            "parar_s": parar_s}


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

# Carga parada (adendo 4): o thread do mic dorme 300 ms comecando 0,1 s antes do Parar, sem carga de GIL.
# O dreno entrega ao mic tudo o que o WASAPI produziu ate ele acordar, inclusive os ~0,2 s DEPOIS do
# Parar que o sistema (cortado no Parar) nao tem: `deficit_mic_ms` fica perto de -cauda, e o
# `deficit_corrigido` (deficit + cauda) perto de 0. Sem dreno o mic perde a parada toda (~300 ms).
from test_gravacao_sob_carga import cauda_pos_parar_ms, montar_carga, nivel_com_parada  # noqa: E402

# Carga `cpu` da noite (25/11, 2a): 14 processos soltos + 1 preso a cada nucleo que o Windows deixa parado, contra
# a de antes (so os 14 soltos). Sem som, o gravador inteiro sobre o WASAPI falso, 20 s cada. SO COMPARA (o falso
# em tempo real sob 14 processos de carga e ruidoso de dia: a mesma carga de antes deu `stop()` de 9 s aqui contra
# ~0,45 s no hardware); so a gravacao perdida inteira ou 2 s a mais de zeros que a carga de antes contam como falha.
# Presa a TODOS os nucleos a carga tirou o tempo do gravador (8 a 9 s de zeros): por isso nao e a escolhida.
def _carga_cpu_livre(_c, _p):
    import subprocess
    ps = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(os.cpu_count() or 1)]
    def desliga():
        for p in ps:
            p.kill()
        for p in ps:
            p.wait(timeout=10)
    return desliga


_cs = {}
for _nome, _montar in (("antes (14 soltos)", _carga_cpu_livre), ("agora (+ presos nos parados)", montar_carga)):
    print(f"corrida 3: COM o conserto, carga cpu {_nome}, 20 s")
    _desliga = _montar("cpu", threading.Event())
    try:
        time.sleep(2.0)
        _cs[_nome] = corrida(True, carga=0, seg=20)
    finally:
        _desliga()
    print("  ", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in _cs[_nome].items()})
_a, _b = _cs["antes (14 soltos)"], _cs["agora (+ presos nos parados)"]
ok(_b["mp3"] is not None, "carga cpu nova: a gravacao nao se perde")
_za, _zb = (_a["inv_mic"] or 0) + (_a["inv_sys"] or 0), (_b["inv_mic"] or 0) + (_b["inv_sys"] or 0)
ok(_zb <= _za + 2.0, f"carga cpu nova: zeros do Relogio (mic+sys) {_zb:.2f} s contra {_za:.2f} s da carga de antes (+2 s de folga)")

corrigido = {}
for _sem in (False, True):
    _t0, _paradas = [None], []
    _nivel = nivel_com_parada(20, 0.3, _t0, _paradas)
    _c = corrida(True, carga=0, seg=20, on_level=lambda k, v, f=_nivel: f(k, v), sem_dreno=_sem, t0_ref=_t0)
    _cauda = cauda_pos_parar_ms(_paradas, 300.0, _c["parar_s"])
    corrigido[_sem] = _c["deficit_ms"] + _cauda
    print(f"  parada {'SEM' if _sem else 'COM'} dreno: deficit {_c['deficit_ms']:+.0f} ms, cauda pos-Parar "
          f"{_cauda:.0f} ms, corrigido {corrigido[_sem]:+.0f} ms, paradas {_paradas}, stop {_c['stop_ms']:.0f} ms")
ok(abs(corrigido[False]) < 30, f"carga parada COM dreno: deficit corrigido {corrigido[False]:+.0f} ms (limite < 30)")
ok(corrigido[True] >= 200, f"carga parada SEM dreno: o mic perde a parada ({corrigido[True]:+.0f} ms, minimo 200)")

captura.gil_normal()
ok(sys.getswitchinterval() == 0.005, "gil_normal sem gil_curto antes nao muda nada")
captura.gil_curto()
captura.gil_curto()
ok(sys.getswitchinterval() == captura.GIL_TROCA_S, "gil_curto baixa o intervalo, e a 2a chamada nao troca o guardado")
captura.gil_normal()
ok(sys.getswitchinterval() == 0.005, "gil_normal devolve o de antes")

# O guard: leitor que abre o dispositivo DEPOIS do Parar nao baixa o intervalo (ninguem o devolveria);
# antes do Parar baixa. `drenar_cauda` fica de mentira, o que se prova e so o intervalo.
_drenar = captura.drenar_cauda
captura.drenar_cauda = lambda *a, **k: None
try:
    _ev = threading.Event()
    _ev.set()
    captura.ler_canal(object(), 480, _ev, threading.Event(), [], threading.Lock(), lambda v: None)
    ok(sys.getswitchinterval() == 0.005, "ler_canal com o Parar ja ligado nao baixa o intervalo")
finally:
    captura.drenar_cauda = _drenar
    captura.gil_normal()


class Render:
    """Render falso em tempo real: buffer de 2048 quadros (42,7 ms, o do player do soundcard) que
    esvazia a 48 kHz; conta os underruns (o buffer chega a zero com som ainda por tocar)."""

    def __init__(self):
        self.fill, self.t, self.under, self.parado, self.em = 0.0, NS(), 0, 0.0, False

    def _tick(self):
        agora = NS()
        gasto, self.t = (agora - self.t) / 1e9 * 48000, agora
        if gasto >= self.fill:
            self.parado += (gasto - self.fill) / 48000
            if not self.em:
                self.under, self.em = self.under + 1, True
            self.fill = 0.0
        else:
            self.fill -= gasto

    def livre(self):
        EXTERNA()
        self._tick()
        return int(2048 - self.fill)

    def escreve(self, n):
        EXTERNA()
        EXTERNA()
        self._tick()
        self.em = self.em and n == 0
        self.fill += n


def player(parar, rd):
    """O laco de `_Player.play` do soundcard: consulta o espaco, dorme 1 ms se nao ha, senao escreve."""
    while not parar.is_set():
        resto = 4800
        while resto > 0 and not parar.is_set():
            livre = rd.livre()
            if livre == 0:
                time.sleep(0.001)
                continue
            n = min(livre, resto)
            rd.escreve(n)
            resto -= n


def leitor(w, parar):
    w._record_chunk = captura.Relogio(w, parar, pacote=lambda rr: rr.pacote(rr))
    while not parar.is_set():
        np.ascontiguousarray(mf._Recorder.record(w, 1024)[:, 0])


def sim_player(seg, carga, leitores):
    sys.setswitchinterval(0.005)
    parar, rd, t0 = threading.Event(), Render(), NS() + 100_000_000
    ths = [threading.Thread(target=player, args=(parar, rd))]
    ths += [threading.Thread(target=leitor, args=(Wasapi(1, t0), parar)) for _ in range(leitores)]
    ths += [threading.Thread(target=queima, args=(parar,)) for _ in range(carga)]
    for t in ths:
        t.daemon = True
        t.start()
    time.sleep(seg)
    parar.set()
    for t in ths:
        t.join(timeout=5)
    print(f"  player falso, {seg:.0f} s, carga {carga}, leitores {leitores}: {rd.under} underruns, "
          f"{rd.parado:.2f} s de silencio")


def extras():
    """So imprime (nada conta como falha): de onde vieram os numeros do roadmap e da armadilha."""
    print("varredura do intervalo de troca (gravador inteiro, 1 e 3 threads de carga):")
    original = captura.GIL_TROCA_S
    try:
        for carga, ivs in ((1, (0.005, 0.002, 0.001, 0.0005, 0.00025)), (3, (0.0005, 0.00025))):
            for iv in ivs:
                captura.GIL_TROCA_S = iv
                c = corrida(True, carga=carga)
                print(f"  carga {carga}, intervalo {iv * 1000:g} ms: mp3 {c['mp3']}, stop {c['stop_ms']:.0f} ms, "
                      f"zeros mic {c['inv_mic']}, sys {c['inv_sys']}")
    finally:
        captura.GIL_TROCA_S = original
    print("player do soundcard no mesmo processo da carga (render falso):")
    sim_player(30, 0, 2)
    sim_player(30, 1, 0)
    sim_player(30, 1, 2)


if EXTRAS:
    extras()
shutil.rmtree(HOME, ignore_errors=True)
print(f"captura sob GIL: falhas {falhas}")
sys.exit(1 if falhas else 0)
