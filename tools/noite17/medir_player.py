"""Sem som: o player a parte (dispositivo FALSO) sob a carga, na ordem da corrida: carga, abrir o player,
espera de 2 s (o head-start da cpu), `go`, sinal de `dur` s. Imprime quanto levou para ficar pronto, do go ao
1o bloco do sinal e o pior atraso de um bloco contra o tempo real. Uso: python medir_player.py <carga> [dur] [n]
(carga: nenhuma | cpu; RECO_TOCA_PRIO=0 desliga a prioridade do filho)."""
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["RECO_TOCA_FALSA"] = "1"
import test_gravacao_sob_carga as t  # noqa: E402
import toca_processo as tp  # noqa: E402

carga, dur, n = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 8.0, int(sys.argv[3]) if len(sys.argv) > 3 else 3
for _ in range(n):
    parar, pl, linhas = threading.Event(), None, []
    desliga = t.montar_carga(carga, parar)
    try:
        t0 = time.perf_counter()
        pl = tp.Player(np.zeros(int(dur * 48000), np.float32), parar)
        pronto_s = time.perf_counter() - t0
        time.sleep(2.0)
        if pl.go():
            threading.Timer(dur + 10, parar.set).start()      # teto: o filho nunca fica tocando para sempre
            pl.esperar()
    finally:
        parar.set()
        if pl is not None:
            linhas = pl.fechar()
        desliga()
    print(f"carga={carga} prio={os.environ.get('RECO_TOCA_PRIO', '1')} pronto_em={pronto_s:.2f}s {tp._fim(linhas)}", flush=True)
    time.sleep(2.0)
