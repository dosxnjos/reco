"""Gera o sinal sintetico da noite do #17 (ruido em silabas, pausas de 20 a 120 ms, semente 23), 400 s a 48 kHz.
Mesmo arquivo da noite de 18/11 (escolhido em 17/11 23:07: 11/11 janelas contra 10/11 do `sintetica`).
Uso: python gera_sinal.py <saida.wav>   (SEM -I: o scipy mora no site do usuario e o modo isolado nao o acha; 25/11)"""
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import lfilter

rng = np.random.default_rng(23)
n = 400 * 48000
env, i = np.zeros(n), 0
while i < n:
    sil = int(rng.uniform(0.08, 0.30) * 48000)
    env[i:i + sil] = rng.uniform(0.6, 1.0) * np.hanning(sil)[:n - i]
    i += sil + int(rng.uniform(0.02, 0.12) * 48000)
x = lfilter([1.0], [1.0, -0.5], rng.standard_normal(n)) * env
x = (x / np.max(np.abs(x)) * 0.5).astype(np.float32)
wavfile.write(sys.argv[1], 48000, x)
print("ok", len(x) / 48000, "s; ocupacao", round(float(np.mean(env > 0.05)), 2))
