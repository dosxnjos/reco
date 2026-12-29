"""Testes do encoder streaming — duração, sincronia L/R e pareamento dos canais.

Roda sem hardware: exercita MP3Writer e DualRecorder._pump diretamente.
    python tools/test_encoder.py
"""
import sys, time, math
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np
import av
import reco

OUT = Path(__file__).resolve().parent
CAP = reco.CAPTURE_SR
fails = []


def check(label, ok, detail=""):
    print(f"  {'OK ' if ok else 'FALHOU'}  {label}{'  — ' + detail if detail else ''}")
    if not ok:
        fails.append(label)


def tone(freq, n, sr=CAP, start=0):
    tt = (np.arange(n) + start) / sr
    return (0.3 * np.sin(2 * math.pi * freq * tt)).astype(np.float32)


def band_peak(x, sr=reco.OUT_SR):
    S = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return float(np.fft.rfftfreq(len(x), 1 / sr)[S.argmax()])


def read_mp3(path):
    """(duração declarada pelo header, canais decodificados)."""
    with av.open(str(path)) as c:
        declared = c.duration / av.time_base
        rs = av.audio.resampler.AudioResampler(format="fltp", layout="stereo",
                                               rate=reco.OUT_SR)
        buf = [r.to_ndarray() for f in c.decode(audio=0) for r in rs.resample(f)]
        buf += [r.to_ndarray() for r in rs.resample(None)]
    arr = np.concatenate(buf, axis=1)
    return declared, arr


print("\n[1] MP3Writer: duração, header Xing e separação de canais")
SECS, BLK = 60, 1024
p = OUT / "t_writer.mp3"
w = reco.MP3Writer(p, CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR)
pos = 0
t0 = time.perf_counter()
while pos < SECS * CAP:
    n = min(BLK, SECS * CAP - pos)
    w.feed(tone(440, n, start=pos), tone(1500, n, start=pos))   # L=440 Hz, R=1500 Hz
    pos += n
t_feed = time.perf_counter() - t0
t0 = time.perf_counter()
w.close()
t_close = time.perf_counter() - t0

head = p.read_bytes()[:4096]
declared, arr = read_mp3(p)
real = arr.shape[1] / reco.OUT_SR
check("header Xing presente", head.find(b"Xing") > 0 or head.find(b"Info") > 0)
check("duração declarada == real", abs(declared - SECS) < 0.1,
      f"declarada {declared:.2f}s, esperada {SECS}s, decodificada {real:.2f}s")
check("L é o mic (440 Hz)", abs(band_peak(arr[0][:16384]) - 440) < 15,
      f"pico em {band_peak(arr[0][:16384]):.0f} Hz")
check("R é o sistema (1500 Hz)", abs(band_peak(arr[1][:16384]) - 1500) < 15,
      f"pico em {band_peak(arr[1][:16384]):.0f} Hz")
check("close() é instantâneo", t_close < 0.5, f"{t_close*1000:.0f} ms")
print(f"       encode ao vivo de {SECS}s levou {t_feed:.2f}s de CPU "
      f"({t_feed/SECS*100:.1f}% de um núcleo); arquivo {p.stat().st_size/1024:.0f} KB")

print("\n[2] Sincronia: canais chegando desalinhados (o encoder só pareia o comum)")
r = reco.DualRecorder()
r._writer = reco.MP3Writer(OUT / "t_sync.mp3", CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR)
r._mic_live = r._sys_live = True
# ⚠️ `_al_estado = "off"` porque este bloco testa o PAREAMENTO, e desde 19/08 o
# `_pump` retém o áudio nos primeiros segundos para estimar o offset entre os
# canais (Fase 1 do roadmap do antieco) — com o alinhamento ativo, um pump de
# 1000 amostras não escreve nada, de propósito. O alinhamento tem teste próprio:
# tools/test_alinhamento.py.
r._al_estado = "off"
r._mic_chunks[:] = [np.ones(3000, np.float32) * 0.5]      # mic 3000 à frente
r._sys_chunks[:] = [np.ones(1000, np.float32) * 0.5]
r._pump()
check("só o trecho comum é encodado", r._writer.samples == 1000,
      f"{r._writer.samples} amostras")
check("sobra do mic fica em buffer", len(r._buf_mic) == 2000 and len(r._buf_sys) == 0,
      f"mic {len(r._buf_mic)}, sys {len(r._buf_sys)}")
r._sys_chunks[:] = [np.ones(2000, np.float32) * 0.5]      # sistema alcança
r._pump()
check("o par alcançado é encodado", r._writer.samples == 3000,
      f"{r._writer.samples} amostras")
r._writer.discard()

print("\n[3] Canal morto vira silêncio (não trava o outro)")
r = reco.DualRecorder()
r._writer = reco.MP3Writer(OUT / "t_dead.mp3", CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR)
r._mic_live, r._sys_live = False, True                    # mic nunca abriu
r._sys_chunks[:] = [np.ones(5000, np.float32) * 0.5]
r._pump()
check("sistema flui sem o mic", r._writer.samples == 5000, f"{r._writer.samples} amostras")
r._writer.discard()

print("\n[4] Pump final: rabo de um canal é preenchido com silêncio")
r = reco.DualRecorder()
r._writer = reco.MP3Writer(OUT / "t_final.mp3", CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR)
r._mic_live = r._sys_live = True
r._al_estado = "off"                                      # ver a nota do bloco [2]
r._mic_chunks[:] = [np.ones(4000, np.float32) * 0.5]
r._sys_chunks[:] = [np.ones(1000, np.float32) * 0.5]
r._pump(final=True)
check("nada é descartado no fim", r._writer.samples == 4000, f"{r._writer.samples} amostras")
r._writer.discard()

print("\n[5] Escritor aquecido (#17, 26/11): o silêncio de aquecimento não conta e a duração bate")
# `aquecido()` passa 20 ms de silêncio pelo reamostrador/codificador antes das threads de captura, para o 1º feed
# de verdade (os ~10 s retidos pelo alinhamento) não segurar a GIL por ~1,3 s com a CPU cheia.
p5 = OUT / "t_aquecido.mp3"
w = reco.MP3Writer(p5, CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR).aquecido()
check("aquecido() devolve o próprio escritor e não conta amostras", w.samples == 0, f"{w.samples} amostras")
check("o aquecimento de fato passou pelo codificador (pts avançou)", w._pts > 0, f"pts {w._pts}")
wf = reco.MP3Writer(OUT / "t_aq_falha.mp3", CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR)
class _Quebrado:                                           # reamostrador que falha: o aquecimento não pode deixar `samples` sujo
    def resample(self, *_a):
        raise RuntimeError("falha de teste")
wf._rs = _Quebrado()
wf.aquecido()
check("aquecimento que falha não deixa amostras contadas", wf.samples == 0, f"{wf.samples} amostras")
wf._rs = None
wf._cont.close(); wf._cont = None
(OUT / "t_aq_falha.mp3").unlink(missing_ok=True)
r = reco.DualRecorder()
r._writer = w                                              # nada alimentado: segue «nada capturado»
try:
    r.stop()
    check("sem áudio de verdade continua NoAudioCaptured", False, "não levantou")
except reco.NoAudioCaptured:
    check("sem áudio de verdade continua NoAudioCaptured", True)
check("o arquivo de um escritor sem áudio é descartado", not p5.exists())
w = reco.MP3Writer(p5, CAP, reco.OUT_SR, reco.OUT_CH, reco.MP3_BR).aquecido()
SECS5 = 5
pos = 0
while pos < SECS5 * CAP:
    n = min(BLK, SECS5 * CAP - pos)
    w.feed(tone(440, n, start=pos), tone(1500, n, start=pos))
    pos += n
w.close()
declared, arr = read_mp3(p5)
extra = declared - SECS5
check("duração = gravada + ~20 ms do aquecimento", 0.015 < extra < 0.1, f"declarada {declared:.3f}s para {SECS5}s")
check("L e R seguem separados depois do aquecimento",
      abs(band_peak(arr[0][4096:20480]) - 440) < 15 and abs(band_peak(arr[1][4096:20480]) - 1500) < 15)
check("os dois canais têm o mesmo silêncio no começo", np.abs(arr[:, :64]).max() < 0.02,
      f"pico nos 1ºs 64 quadros {float(np.abs(arr[:, :64]).max()):.4f}")

for f in ("t_writer.mp3", "t_aquecido.mp3"):
    (OUT / f).unlink(missing_ok=True)
print(f"\n{'TUDO OK' if not fails else 'FALHAS: ' + ', '.join(fails)}\n")
sys.exit(1 if fails else 0)
