"""Toca um sinal sintetico num PROCESSO a parte (usado por `test_gravacao_sob_carga.py`, #17).

25/11/2026: o player do soundcard (buffer de 42 ms, laco de consulta) no MESMO processo da carga `gil`
ficava sem a GIL e dava underrun (sem som, com um render falso em tempo real: 298 em 30 s, 4,7 s de
silencio, contra 1 sem carga). O loopback gravava o buraco do proprio player e o canal do sistema saia
cheio de zeros, o que nao e defeito do gravador. Em processo a parte a carga so pega o gravador, que
e o que se mede.

    toca_processo(x, parar)      alvo de thread: toca `x` (float32 mono 48 kHz) ate acabar ou `parar`
    python tools/toca_processo.py <arquivo.npy>      o filho: diz `pronto`, espera `go` na entrada
                                                     e toca; so numpy e soundcard (nada de reco)

`RECO_TOCA_FALSA=1` troca o dispositivo por um que so conta quadros no ritmo do tempo real (autoteste,
sem som): `python tools/toca_processo.py --autoteste`.
"""
import contextlib
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np


def filho(caminho):
    x = np.load(caminho)
    if os.environ.get("RECO_TOCA_FALSA"):
        class Falso:
            quadros = 0

            def play(self, d):
                self.quadros += len(d)
                time.sleep(len(d) / 48000)                    # no ritmo do tempo real, como o player
        ctx = contextlib.nullcontext(Falso())
    else:
        import soundcard as sc
        ctx = sc.default_speaker().player(samplerate=48000, channels=1, blocksize=2048)
    with ctx as pl:
        print("pronto", flush=True)
        if not sys.stdin.readline():                          # o pai morreu: nao toca
            return 0
        # Depois do `go`, o fim da entrada (o pai fechou ou morreu, mesmo sem `finally`, como no assert
        # do LAME) para o som: sem isso o filho tocaria o resto do sinal sem dono.
        threading.Thread(target=lambda: (sys.stdin.read(), os._exit(1)), daemon=True).start()
        for i in range(0, len(x), 4800):
            pl.play(x[i:i + 4800])
        if os.environ.get("RECO_TOCA_FALSA"):
            print(f"fim quadros={pl.quadros} reco_importado={'reco' in sys.modules}", flush=True)
    return 0


def toca_processo(x, parar):
    """Toca `x` num processo filho e devolve as linhas que ele imprimiu. O filho abre o player e diz
    `pronto` (ate 30 s); so entao o pai manda `go`, para o som comecar logo depois do `start()` do
    gravador. `parar` (Event) mata o filho."""
    linhas = []
    with tempfile.TemporaryDirectory() as tmp:
        npy = Path(tmp) / "fala.npy"
        np.save(npy, np.asarray(x, dtype=np.float32))
        p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(npy)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def le():
            for ln in p.stdout:
                linhas.append(ln.strip())
        leitor = threading.Thread(target=le, daemon=True)
        leitor.start()
        try:
            fim = time.perf_counter() + 30.0
            while "pronto" not in linhas and p.poll() is None and time.perf_counter() < fim:
                time.sleep(0.05)
            if "pronto" not in linhas:                        # sem isso o canal do sistema sairia vazio sem aviso
                print(f"[toca] o filho nao disse pronto (rc={p.poll()}, {linhas}): SEM SOM nesta corrida",
                      flush=True)
            if "pronto" in linhas and not parar.is_set():
                try:
                    p.stdin.write("go\n")
                    p.stdin.flush()
                except OSError:                               # o filho morreu: sem som, a corrida diz
                    return linhas
                while p.poll() is None and not parar.wait(0.1):
                    pass
        finally:
            p.kill()
            p.wait(timeout=10)
            leitor.join(timeout=2)          # a ultima linha (`fim ...`) pode ainda estar a caminho
    return linhas


def autoteste():
    """O encanamento com o dispositivo falso (sem som): o filho avisa `pronto`, recebe `go`, toca tudo
    e nao importa o reco; `parar` mata o filho logo. Devolve o numero de falhas."""
    f, antes = 0, os.environ.get("RECO_TOCA_FALSA")
    os.environ["RECO_TOCA_FALSA"] = "1"

    def ok(cond, msg):
        nonlocal f
        f += not cond
        print(("OK    " if cond else "FALHA ") + msg)
    try:
        t = time.perf_counter()
        linhas = toca_processo(np.zeros(48000 * 2, np.float32), threading.Event())
        ok("pronto" in linhas and "fim quadros=96000 reco_importado=False" in linhas,
           f"filho: pronto, go, 96000 quadros tocados e sem importar o reco ({linhas}, "
           f"{time.perf_counter() - t:.1f} s)")
        parar = threading.Event()
        threading.Timer(2.5, parar.set).start()
        t = time.perf_counter()
        linhas = toca_processo(np.zeros(48000 * 60, np.float32), parar)
        dt = time.perf_counter() - t
        ok(dt < 12 and not any(ln.startswith("fim") for ln in linhas),
           f"`parar` mata o filho no meio do sinal de 60 s ({dt:.1f} s)")
        parar = threading.Event()
        parar.set()
        t = time.perf_counter()
        linhas = toca_processo(np.zeros(48000 * 60, np.float32), parar)
        ok(time.perf_counter() - t < 12 and not any(ln.startswith("fim") for ln in linhas),
           "`parar` ja ligado: nao toca nada")
    finally:
        if antes is None:
            os.environ.pop("RECO_TOCA_FALSA", None)
        else:
            os.environ["RECO_TOCA_FALSA"] = antes
    return f


if __name__ == "__main__":
    if sys.argv[1:] == ["--autoteste"]:
        n = autoteste()
        print(f"toca_processo: falhas {n}")
        sys.exit(1 if n else 0)
    rc = filho(sys.argv[1])
    sys.stdout.flush()
    os._exit(rc)                    # nao espera o thread que le a entrada (travaria o fim do interpretador)
