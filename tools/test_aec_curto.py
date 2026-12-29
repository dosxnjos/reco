"""Teste sem hardware: `cancel_echo` com pedaço menor que um quadro da FFT (26/11/2026).

A gravação de 9 min de 26/11 15:04 não transcrevia: `[erro] noverlap must be less than nperseg`. O resto de uma janela
(ou uma fala curta recortada pelo VAD) chegava ao `cancel_echo` com 640 amostras, menos que `nfft`=1024, e o `stft` do
scipy quebrava, derrubando a transcrição inteira. Agora o pedaço curto volta como entrou (não há eco a cancelar em
menos de 64 ms) e o resto da gravação segue.

    python tools/test_aec_curto.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import reco

falhas = []


def check(ok, msg):
    print(f"  {'OK ' if ok else 'FALHOU'}  {msg}")
    if not ok:
        falhas.append(msg)


rng = np.random.default_rng(7)
for n in (0, 1, 640, 1023):
    mic = (rng.standard_normal(n) * 0.1).astype(np.float32)
    ref = (rng.standard_normal(n) * 0.1).astype(np.float32)
    try:
        out = reco.cancel_echo(mic, ref)
        check(len(out) == n and np.array_equal(out, mic), f"pedaço de {n} amostras volta igual, sem erro")
    except Exception as e:
        check(False, f"pedaço de {n} amostras levantou {type(e).__name__}: {e}")

# O caso do app: o mic tem o tamanho certo e a referência vem curta (ou o contrário).
mic = (rng.standard_normal(16000) * 0.1).astype(np.float32)
try:
    out = reco.cancel_echo(mic, mic[:640])
    check(len(out) == len(mic), "referência curta com mic inteiro volta sem erro")
except Exception as e:
    check(False, f"referência curta levantou {type(e).__name__}: {e}")

# Um quadro inteiro ou mais segue o caminho de sempre (o tamanho da saída bate).
for n in (1024, 4000, 48000):
    mic = (rng.standard_normal(n) * 0.1).astype(np.float32)
    ref = (rng.standard_normal(n) * 0.1).astype(np.float32)
    out = reco.cancel_echo(mic, ref)
    check(len(out) == n, f"pedaço de {n} amostras passa pelo cancelamento e mantém o tamanho")

print(f"aec curto: falhas {len(falhas)}")
sys.exit(1 if falhas else 0)
