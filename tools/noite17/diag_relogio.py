"""Roda tools/test_gravacao_sob_carga.py de uma copia e, no fim, imprime os contadores do
captura.Relogio (A2) por canal: emitidos, inventados (= buraco_s de zeros de buraco real, no
`_acertar`, + espera_s de zeros inventados apos SILENCIO_S sem pacote, no `_inventar`), cortados,
o maior atraso de leitura de um pacote (lag_max_ms: leitor preso) e os primeiros zeros acima de
100 ms (segundo, tipo, duracao). Copia sem esses contadores (a da 18/11) imprime so os tres
primeiros; sem A2 imprime "sem Relogio". Nada muda no codigo do Reco.
Uso: python diag_relogio.py <raiz da copia> <args da ferramenta...>"""
import sys
import threading
from pathlib import Path

raiz = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(raiz / "tools"))
sys.path.insert(0, str(raiz))

REL = []
try:
    import captura
    _init = captura.Relogio.__init__

    def init(self, *a, **k):
        _init(self, *a, **k)
        nome = getattr(getattr(threading.current_thread(), "_target", None), "__name__", "")
        REL.append(("mic" if "mic" in nome else "sys", self))
    captura.Relogio.__init__ = init
except (ImportError, AttributeError):
    captura = None

import time  # noqa: E402

import reco  # noqa: E402
import test_gravacao_sob_carga as t  # noqa: E402

# 26/11 (diagnostico, sem criterio; nada muda no codigo do Reco): a pausa de ~3 s das corridas `cpu` cai a 11,9-14,5 s do
# inicio, nos dois canais. Anota (seg desde o start): quando e quanto dura cada `estimar_offset` (ALINHA) e cada
# `MP3Writer.feed` lento (FEED), os modulos importados durante a gravacao (IMPORTS) e todo atraso > 150 ms de uma thread
# de 10 ms deste processo (RELOGIO10MS): se ela tambem para, e o processo todo; se nao, so a captura (WASAPI).
ALINHA, FEED, IMPORTS, ATRASOS, T0 = [], [], [], [], [None]
_start, _est = reco.DualRecorder.start, reco.estimar_offset


def start(self, *a, **k):
    T0[0] = time.perf_counter()
    return _start(self, *a, **k)


def estimar(*a, **k):
    ini = time.perf_counter()
    try:
        return _est(*a, **k)
    finally:
        ALINHA.append((round(ini - (T0[0] or ini), 1), round((time.perf_counter() - ini) * 1000)))


reco.DualRecorder.start, reco.estimar_offset = start, estimar
_feed = reco.MP3Writer.feed


def feed(self, *a, **k):
    ini = time.perf_counter()
    try:
        return _feed(self, *a, **k)
    finally:
        ms = round((time.perf_counter() - ini) * 1000)
        if not FEED or ms > 300:
            FEED.append((round(ini - (T0[0] or ini), 1), ms))


reco.MP3Writer.feed = feed


def _aud(ev, args):
    if ev == "import" and T0[0] is not None:
        IMPORTS.append((round(time.perf_counter() - T0[0], 1), args[0]))


sys.addaudithook(_aud)


def _ticker():
    ult = time.perf_counter()
    while True:
        time.sleep(0.01)
        agora = time.perf_counter()
        if agora - ult > 0.15 and T0[0] is not None:
            ATRASOS.append((round(ult - T0[0], 1), round((agora - ult) * 1000)))
        ult = agora


threading.Thread(target=_ticker, daemon=True).start()

sys.argv = ["test_gravacao_sob_carga.py"] + sys.argv[2:]
try:
    rc = t.main()
finally:
    print(f"ALINHA chamadas(seg_desde_o_start, ms)={ALINHA[:6]}", flush=True)
    print(f"FEED 1a chamada e as > 300 ms (seg, ms)={FEED[:8]}", flush=True)
    print(f"IMPORTS durante a gravacao: total={len(IMPORTS)} entre 8 e 18 s={[x for x in IMPORTS if 8 <= x[0] <= 18][:20]}",
          flush=True)
    print(f"RELOGIO10MS atrasos > 150 ms deste processo (seg, ms)={ATRASOS[:12]}", flush=True)
    if not REL:
        print("RELOGIO sem Relogio nesta copia", flush=True)
    for canal, r in REL:
        # as 3 primeiras chaves são as da noite de 18/11 (inventados_s = buraco_s + espera_s)
        linha = (f"RELOGIO {canal} emitidos_s={r.emitidos / r.sr:.1f} inventados_s={r.inventados / r.sr:.2f} "
                 f"cortados_s={r.cortados / r.sr:.2f}")
        if hasattr(r, "buracos"):                       # copia da noite de 18/11: so as tres de cima
            linha += (f" buraco_s={r.buracos / r.sr:.2f} espera_s={r.esperas / r.sr:.2f} "
                      f"lag_max_ms={r.lag_max_ns / 1e6:.0f} eventos={r.eventos[:12]}")
        if hasattr(r, "descont"):                       # 25/11 (2a): hora, tamanho e salto de cada marca
            linha += f" avisos={r.n_descont} descont={r.descont[:12]}"
        print(linha, flush=True)
sys.exit(rc if isinstance(rc, int) else 0)
