"""Gravacao REAL com audio tocando: confere se os canais saem alinhados.

E a prova ponta a ponta da Fase 1 (roadmap 2026-08-19-melhoria-antieco-de-verdade).
Sem audio tocando pelos alto-falantes nao existe conteudo comum entre mic e
loopback, e nao ha o que medir — por isso este teste TOCA som na maquina.

    python tools/test_gravacao_alinhada.py [segundos] sintetica|<arquivo> --pode-tocar [--guardar]

Toca fala pelo alto-falante padrao enquanto grava pelos dispositivos padrao, e no
fim mede o atraso entre os canais do MP3 gerado.

SOM PELA CAIXA SO COM O "PODE" DO GABRIEL NA HORA (16/11/2026: um teste tocou por
mais de uma hora e meia uma reuniao dele gravada naquela manha). Sem `--pode-tocar`
nao toca nada. A fala e SINTETICA (`sintetica`: ruido em silabas, semente fixa) ou
um arquivo de som sintetico; nunca gravacao de ninguem: recusa arquivo dentro de
Documents/Reco ou com "reco" no nome, e nao ha mais padrao que pegue a gravacao
mais nova (`fonte_recusada`, `fala_para_tocar`).

Gate: |atraso residual| < 160 amostras @16 kHz (10 ms). Antes da Fase 1 o mesmo
arquivo dava 3241 amostras (203 ms), e outra gravacao dava -6385 (-399 ms).

Apaga o MP3 no fim (passe --guardar para manter).

Nada de emoji nos prints: o console desta maquina e cp1252 e um caractere fora
dele derruba o script com UnicodeEncodeError no meio do teste.
"""
import os
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import av                                                          # noqa: E402
from scipy.signal import lfilter                                   # noqa: E402

import reco                                                        # noqa: E402

SECS, FONTE = 50.0, None
for _arg in [a for a in sys.argv[1:] if not a.startswith("-")]:
    try:
        SECS = float(_arg)
    except ValueError:
        FONTE = _arg
GUARDAR = "--guardar" in sys.argv
PODE_TOCAR = "--pode-tocar" in sys.argv
OUT = Path(__file__).resolve().parents[1] / "temp"
OUT.mkdir(exist_ok=True)
GATE = 160          # amostras @16 kHz = 10 ms
SINTETICA = "sintetica"
PULO_S = 300.0      # arquivo longo: comeca 5 min adentro


def fala_sintetica(dur_s, semente=17):
    """Fala de mentira a 48 kHz: ruido colorido em silabas de 80-300 ms com pausas de
    20-400 ms (semente fixa). Banda larga, para o `estimar_offset` ter onde travar
    (tom puro nao serve); nao e gravacao de ninguem."""
    rng = np.random.default_rng(semente)
    n = int(dur_s * 48000)
    env, i = np.zeros(n), 0
    while i < n:
        sil = int(rng.uniform(0.08, 0.30) * 48000)
        env[i:i + sil] = rng.uniform(0.3, 1.0) * np.hanning(sil)[:n - i]
        i += sil + int(rng.uniform(0.02, 0.40) * 48000)
    x = lfilter([1.0], [1.0, -0.9], rng.standard_normal(n)) * env
    return (x / (float(np.max(np.abs(x))) or 1.0) * 0.5).astype(np.float32)


def _dentro(p, pasta):
    a, b = (os.path.normcase(os.path.realpath(str(x))) for x in (p, pasta))
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def fonte_recusada(fonte):
    """Motivo para NAO tocar `fonte` pela caixa (None = pode). Gravacao do Gabriel
    nunca: nada dentro de Documents/Reco nem com "reco" no nome do arquivo."""
    if fonte is None:
        return "sem fala: passe 'sintetica' ou um arquivo de som sintetico"
    if str(fonte) == SINTETICA:
        return None
    p = Path(fonte)
    partes = [x.lower() for x in p.parts]
    if _dentro(p, reco.default_output_dir()) or any(
            a == "documents" and b == "reco" for a, b in zip(partes, partes[1:], strict=False)):
        return "fica dentro de Documents/Reco (gravacao do Gabriel): recusado"
    if "reco" in p.name.lower():
        return "o nome do arquivo tem 'reco' (cara de gravacao do app): recusado"
    if not p.is_file():
        return f"arquivo nao existe: {p}"
    return None


def fala_para_tocar(dur_s, fonte):
    """(x a 48 kHz, -6 dBFS, Path da fonte) ou (None, None) se o arquivo nao rende
    audio. Levanta ValueError se a fonte e recusada (`fonte_recusada`)."""
    motivo = fonte_recusada(fonte)
    if motivo:
        raise ValueError(f"fala recusada: {motivo}")
    if str(fonte) == SINTETICA:
        return fala_sintetica(dur_s), Path(SINTETICA)
    fonte = Path(fonte)
    n_alvo = int(dur_s * 48000)
    blocos, got = [], 0
    with av.open(str(fonte)) as cont:
        rs = av.audio.resampler.AudioResampler(format="fltp", layout="stereo", rate=48000)
        if cont.duration and cont.duration / av.time_base > PULO_S + dur_s:
            cont.seek(int(PULO_S * av.time_base))
        for frame in cont.decode(audio=0):
            for r_ in rs.resample(frame):
                a = r_.to_ndarray().astype(np.float32)
                blocos.append(a[1] if a.shape[0] > 1 else a[0])     # canal do sistema
                got += a.shape[1]
            if got >= n_alvo:
                break
    if not blocos:
        return None, None
    x = np.concatenate(blocos)[:n_alvo]
    pico = float(np.max(np.abs(x))) or 1.0
    return (x / pico * 0.5).astype(np.float32), fonte     # -6 dBFS: audivel, sem clip


def toca(x, parar):
    import soundcard as sc                      # so aqui: importar o modulo nao toca nada
    spk = sc.default_speaker()
    with spk.player(samplerate=48000, channels=1, blocksize=2048) as pl:
        i = 0
        while not parar.is_set() and i < len(x):
            pl.play(x[i:i + 4800])
            i += 4800


def atraso_do_mp3(path, jan_s=15.0):
    """Atraso residual POR JANELA, e as janelas com correlacao confiavel.

    Medir o arquivo inteiro de uma vez borra o resultado quando houve correcao no
    meio (trechos com atrasos diferentes viram um pico intermediario). O que
    interessa e o pior trecho: e ele que se ouve como eco.
    """
    with av.open(str(path)) as cont:
        rs = av.audio.resampler.AudioResampler(format="fltp", layout="stereo", rate=16000)
        m, s = [], []
        for frame in cont.decode(audio=0):
            for r_ in rs.resample(frame):
                a = r_.to_ndarray().astype(np.float32)
                m.append(a[0])
                s.append(a[1])
    if not m:
        return None, []
    mic, sistema = np.concatenate(m), np.concatenate(s)
    n = min(len(mic), len(sistema))
    mic, sistema = mic[:n], sistema[:n]
    passo = int(jan_s * 16000)
    saida = []
    for i in range(0, n, passo):
        j = min(n, i + passo)
        if j - i < 5 * 16000:
            break
        d, q = reco.estimar_offset(mic[i:j], sistema[i:j], sr=16000)
        saida.append((i / 16000.0, d, q))
    return saida, [x for x in saida if x[2] >= reco.ALIGN_Q_MIN]


def main():
    if not PODE_TOCAR:
        print("este teste TOCA som pela caixa e grava pelo microfone: so com o 'pode' "
              "do Gabriel na hora, e entao --pode-tocar")
        return 2
    try:
        x, fonte = fala_para_tocar(SECS + 5, FONTE)
    except ValueError as e:
        print(e)
        return 2
    if x is None:
        print("a fala nao rendeu audio nenhum")
        return 2
    mics, spks = reco.list_capture_devices()
    mic_id, sys_id = reco.default_mic_id(), reco.default_speaker_id()
    print(f"fala      : {fonte.name} ({len(x)/48000:.0f}s, canal do sistema, -6 dBFS)")
    print(f"mic       : {reco.name_for_id(mics, mic_id)}")
    print(f"sys       : {reco.name_for_id(spks, sys_id)}")
    print(f"\n*** vai TOCAR som pelo alto-falante por ~{SECS:.0f}s "
          f"- e o que gera o eco ***\n")

    r = reco.DualRecorder()
    r.start(mic_id, sys_id, on_error=lambda k, m: print(f"  [erro {k}] {m}"),
            out_sr=reco.OUT_SR, out_channels=reco.OUT_CH, bitrate=reco.MP3_BR,
            out_dir=OUT)
    if not r.recording:
        print("nao iniciou")
        return 1

    parar = threading.Event()
    threading.Thread(target=toca, args=(x, parar), daemon=True).start()
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < SECS:
        time.sleep(1.0)
        resto = SECS - (time.perf_counter() - t0)
        print(f"  gravando... {resto:4.0f}s   align={r.alinhamento()['estado']}",
              end="\r")
    parar.set()
    path = r.stop()
    print(" " * 60, end="\r")

    info = r.alinhamento()
    print(f"\narquivo    : {path.name} ({path.stat().st_size/1024:.0f} KB)")
    print(f"alinhamento: estado={info['estado']} offset={info['offset_amostras']:+d} "
          f"amostras ({info['offset_ms']:+.0f} ms) | deriva: "
          f"{info['ajustes_deriva']} ajuste(s), {info['deriva_amostras']:+d} amostras")
    todas, confiaveis = atraso_do_mp3(path)
    if todas is None:
        print("MP3 vazio - nada a medir")
        return 1
    print("residual por janela de 15 s:")
    for t, d, q in todas:
        marca = "" if q >= reco.ALIGN_Q_MIN else "   (q baixo, ignorada)"
        print(f"  {t:5.0f}s  {d:+6d} amostras  ({d/16000*1000:+6.1f} ms)  "
              f"q={q:.3f}{marca}")
    if not GUARDAR:
        path.unlink(missing_ok=True)
    if not confiaveis:
        print("")
        print("! nenhuma janela com correlacao confiavel: alto-falante mudo? "
              "medida inconclusiva")
        return 2
    pior = max(confiaveis, key=lambda x: abs(x[1]))
    print("")
    print(f"pior janela: {pior[1]:+d} amostras ({pior[1]/16000*1000:+.1f} ms) "
          f"em {pior[0]:.0f}s")
    passou = abs(pior[1]) < GATE
    print(f"\nGATE (|atraso| < {GATE} amostras = 10 ms): "
          f"{'PASSOU' if passou else 'REPROVOU'}")
    return 0 if passou else 1


if __name__ == "__main__":
    sys.exit(main())
