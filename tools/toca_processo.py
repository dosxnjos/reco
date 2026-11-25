"""Toca um sinal sintetico num PROCESSO a parte (usado por `test_gravacao_sob_carga.py`, #17).

25/11/2026: o player do soundcard (buffer de 42 ms, laco de consulta) no MESMO processo da carga `gil`
ficava sem a GIL e dava underrun (sem som, com um render falso em tempo real: 298 em 30 s, 4,7 s de
silencio, contra 1 sem carga). O loopback gravava o buraco do proprio player e o canal do sistema saia
cheio de zeros, o que nao e defeito do gravador. Em processo a parte a carga so pega o gravador, que
e o que se mede.

25/11/2026 (2a): o filho NASCIA depois do `start()` do gravador (spawn do Python, `import numpy` e
`soundcard`, abrir a saida). Sem som, medido: 0,35 a 0,8 s com a maquina livre e 1,2 a 2,3 s sob a carga
`cpu`, so ate poder tocar; o loopback nao entrega pacote em silencio, e o canal do sistema saia com 0,15
a 1,03 s de zeros no comeco (o adendo 3 reprovou 2 corridas por isso). Agora o pai abre o player ANTES
de iniciar o gravador (`Player`, que espera o `pronto`), o filho toca zeros de 21 ms desde que abre (a saida
nao morre de fome e o loopback ja roda) e o pai manda `go` logo depois do `start()`: o sinal comeca na hora.

    Player(x, parar)             abre o filho e espera o `pronto` (ate 30 s); `.go()` comeca o sinal;
                                 `.fechar()` mata o filho e devolve as linhas que ele imprimiu
    toca_processo(x, parar)      alvo de thread: abre, manda `go`, espera acabar ou `parar`, fecha
    python tools/toca_processo.py <arquivo.npy>      o filho: diz `pronto`, toca zeros ate o `go <hora>`
                                                     na entrada e entao o sinal; so numpy e soundcard

`RECO_TOCA_FALSA=1` troca o dispositivo por um que so conta quadros no ritmo do tempo real (autoteste,
sem som): `python tools/toca_processo.py --autoteste`. O filho diz no `fim` quantos quadros de silencio
e de sinal tocou, quanto levou do `go` ao 1o bloco do sinal (`go_ms`) e o pior atraso de um bloco em
relacao ao ritmo do tempo real (`atraso_max_ms`: o instrumento nao pode ser estrangulado pela carga).
"""
import contextlib
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

SR = 48000
BLOCO_SILENCIO = 1024                  # ~21 ms: o `go` espera no maximo um bloco
BLOCO_SINAL = 4800


def _prioridade_acima_do_normal():
    """So o player (nunca o gravador): sem isso a carga `cpu` presa a todos os nucleos o deixaria sem tempo."""
    if os.environ.get("RECO_TOCA_PRIO", "1") == "0":
        return
    try:
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.SetPriorityClass(k.GetCurrentProcess(), 0x00008000)      # ABOVE_NORMAL_PRIORITY_CLASS
    except (AttributeError, OSError):
        pass


class _Falso:
    """Dispositivo que so conta quadros e dorme no ritmo do tempo real, como o player."""

    def __init__(self):
        self.quadros = 0
        self.atraso_max = 0.0
        self._prox = None

    def play(self, d):
        agora = time.perf_counter()
        if self._prox is not None:
            self.atraso_max = max(self.atraso_max, agora - self._prox)
        self.quadros += len(d)
        self._prox = max(agora, self._prox or agora) + len(d) / SR
        time.sleep(len(d) / SR)


def filho(caminho):
    x = np.load(caminho)
    falso = bool(os.environ.get("RECO_TOCA_FALSA"))
    if falso:
        ctx = contextlib.nullcontext(_Falso())
    else:
        import soundcard as sc
        ctx = sc.default_speaker().player(samplerate=SR, channels=1, blocksize=2048)
    go, morreu, go_epoch = threading.Event(), threading.Event(), [0.0]

    def espera_go():
        linha = sys.stdin.readline()
        if not linha:                                         # o pai morreu antes do `go`: nao toca
            morreu.set()
            return
        go_epoch[0] = float(linha.split()[1]) if len(linha.split()) > 1 else time.time()
        go.set()
        # Depois do `go`, o fim da entrada (o pai fechou ou morreu, mesmo sem `finally`, como no assert
        # do LAME) para o som: sem isso o filho tocaria o resto do sinal sem dono.
        sys.stdin.read()
        os._exit(1)
    with ctx as pl:
        _prioridade_acima_do_normal()
        print("pronto", flush=True)
        threading.Thread(target=espera_go, daemon=True).start()
        zeros, silencio = np.zeros(BLOCO_SILENCIO, np.float32), 0
        while not go.is_set() and not morreu.is_set():       # saida alimentada: o loopback ja roda
            pl.play(zeros)
            silencio += BLOCO_SILENCIO
        if morreu.is_set():
            return 0
        go_ms = None
        for i in range(0, len(x), BLOCO_SINAL):
            if go_ms is None:
                go_ms = (time.time() - go_epoch[0]) * 1000
            pl.play(x[i:i + BLOCO_SINAL])
        if falso:
            print(f"fim silencio={silencio} quadros={pl.quadros - silencio} go_ms={go_ms:.0f} "
                  f"atraso_max_ms={pl.atraso_max * 1000:.0f} reco_importado={'reco' in sys.modules}",
                  flush=True)
    return 0


class Player:
    """O filho que toca `x`, aberto e pronto (tocando zeros) quando o construtor volta. `parar` (Event)
    interrompe a espera do `pronto`. `.pronto` diz se o filho chegou la; sem ele a corrida fica sem
    som e o aviso vai para a saida (o canal do sistema sairia vazio sem ninguem dizer)."""

    def __init__(self, x, parar, espera_s=30.0):
        self.linhas, self.parar = [], parar
        self._tmp = tempfile.TemporaryDirectory()
        npy = Path(self._tmp.name) / "fala.npy"
        np.save(npy, np.asarray(x, dtype=np.float32))
        self.p = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(npy)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self._leitor = threading.Thread(target=self._le, daemon=True)
        self._leitor.start()
        fim = time.perf_counter() + espera_s
        while ("pronto" not in self.linhas and self.p.poll() is None and not parar.is_set()
               and time.perf_counter() < fim):
            time.sleep(0.02)
        self.pronto = "pronto" in self.linhas
        if not self.pronto and not parar.is_set():
            print(f"[toca] o filho nao disse pronto (rc={self.p.poll()}, {self.linhas}): SEM SOM nesta corrida",
                  flush=True)

    def _le(self):
        for ln in self.p.stdout:
            self.linhas.append(ln.strip())

    def go(self):
        """Comeca o sinal. False se o filho nao esta pronto ou ja morreu."""
        if not self.pronto or self.parar.is_set():
            return False
        try:
            self.p.stdin.write(f"go {time.time():.6f}\n")
            self.p.stdin.flush()
        except OSError:                                       # o filho morreu: sem som, a corrida diz
            return False
        return True

    def esperar(self):
        while self.p.poll() is None and not self.parar.wait(0.1):
            pass

    def fechar(self):
        self.p.kill()
        self.p.wait(timeout=10)
        self._leitor.join(timeout=2)        # a ultima linha (`fim ...`) pode ainda estar a caminho
        self._tmp.cleanup()
        return self.linhas


def toca_processo(x, parar):
    """Toca `x` num processo filho e devolve as linhas que ele imprimiu (`Player` aberto, `go`, espera)."""
    pl = Player(x, parar)
    try:
        if pl.go():
            pl.esperar()
    finally:
        linhas = pl.fechar()
    return linhas


def _fim(linhas):
    """Os campos `chave=valor` da linha `fim` do filho falso, ou {}."""
    for ln in linhas:
        if ln.startswith("fim "):
            return dict(kv.split("=") for kv in ln.split()[1:])
    return {}


def autoteste():
    """O encanamento com o dispositivo falso (sem som): o filho avisa `pronto`, toca zeros ate o `go`, toca
    o sinal logo depois, nao importa o reco e `parar` o mata. Devolve o numero de falhas."""
    f, antes = 0, os.environ.get("RECO_TOCA_FALSA")
    os.environ["RECO_TOCA_FALSA"] = "1"

    def ok(cond, msg):
        nonlocal f
        f += not cond
        print(("OK    " if cond else "FALHA ") + msg)
    try:
        t = time.perf_counter()
        linhas = toca_processo(np.zeros(SR * 2, np.float32), threading.Event())
        fim = _fim(linhas)
        ok("pronto" in linhas and fim.get("quadros") == str(SR * 2) and fim.get("reco_importado") == "False",
           f"filho: pronto, go, 96000 quadros do sinal e sem importar o reco ({linhas}, "
           f"{time.perf_counter() - t:.1f} s)")
        # O gravador abre o player ANTES do start e manda o go DEPOIS: o filho tem de ter tocado zeros
        # nesse intervalo (saida alimentada) e o sinal tem de comecar logo depois do go.
        pl = Player(np.ones(SR, np.float32) * 0.1, threading.Event())
        try:
            time.sleep(0.5)                                   # o "start() do gravador"
            ok(pl.pronto and pl.p.poll() is None, "Player: pronto e vivo antes do go (o start() cabe nesse intervalo)")
            pl.go()
            pl.esperar()
        finally:
            linhas = pl.fechar()
        fim = _fim(linhas)
        sil, go_ms = int(fim.get("silencio", 0)), float(fim.get("go_ms", 9e9))
        ok(sil >= int(0.4 * SR) and fim.get("quadros") == str(SR),
           f"o filho tocou {sil} quadros de silencio ate o go e depois o sinal inteiro ({fim.get('quadros')})")
        ok(go_ms < 100, f"do go ao 1o bloco do sinal: {go_ms:.0f} ms (limite 100)")
        parar = threading.Event()
        threading.Timer(2.5, parar.set).start()
        t = time.perf_counter()
        linhas = toca_processo(np.zeros(SR * 60, np.float32), parar)
        dt = time.perf_counter() - t
        ok(dt < 12 and not any(ln.startswith("fim") for ln in linhas),
           f"`parar` mata o filho no meio do sinal de 60 s ({dt:.1f} s)")
        parar = threading.Event()
        parar.set()
        t = time.perf_counter()
        linhas = toca_processo(np.zeros(SR * 60, np.float32), parar)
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
