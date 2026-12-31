"""O corte por volume (quem decide as janelas) e o que o Silero diz sobre cada uma (0.3.4).

Fora do `reco.py` porque ele não cresce (trava `tools/tamanho.json`); o `reco.py` importa daqui.

Por quê: o corte por volume chama ruído de voz, e o Whisper inventa frase em cima dele («E aí»,
«Obrigado»). O Silero (`assets/vad/`, MIT, roda no OpenVINO, na CPU) separa voz de ruído.

**O Silero não corta o áudio.** As janelas, a ordem delas e o contexto são os da 0.3.3. Ele só julga a
janela que o Whisper recebeu (no microfone, já sem o eco), e a partir disso `ouvir`:
tira o enchimento sem voz, refaz sem contexto a janela com voz que só voltou enchimento e recupera a
janela em laço. Na primeira 0.3.4 ele cortava o áudio: toda janela mudava e frases reais sumiam
(30/12/2026).

Sem o Silero (arquivo faltando, erro ao carregar ou ao rodar) nada é julgado: sai o que o Whisper disse.
Prova sem hardware: `python tools/test_vad.py`.
"""
import sys
import threading
from pathlib import Path

import numpy as np

from antiloop import na_escrita, so_enchimento

SR = 16000
QUADRO = 512                # amostras por probabilidade (32 ms)
_ANTES = 64                 # amostras do quadro anterior que o modelo também lê
VOZ = 0.5                   # para tirar texto basta não haver quadro acima disto (na dúvida, fica)
FIRME = 0.8                 # quadro em que o Silero tem certeza de que é voz
MIN_FIRMES = 10             # janela com menos quadros firmes (0,3 s) não se refaz: medido em 29/12,
                            # fala real tem 29 ou mais e o «E aí» inventado em cima de estalo, quase sempre 0
FOLGA_S = 0.5               # o horário que o Whisper dá ao trecho é aproximado: procura voz em volta

MODELO = "assets/vad/silero_vad_16k_op15.onnx"


# ── Silero ────────────────────────────────────────────────────────────────────
_trava = threading.Lock()
_modelo = {"pronto": None, "erro": None}


def _caminho_modelo() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / MODELO


def _carregar():
    """O modelo pronto para rodar (uma vez por processo) ou None, com o motivo em `erro()`."""
    with _trava:
        if _modelo["pronto"] is None and _modelo["erro"] is None:
            try:
                import openvino as ov
                _modelo["pronto"] = ov.Core().compile_model(
                    str(_caminho_modelo()), "CPU",
                    {"INFERENCE_NUM_THREADS": 1, "INFERENCE_PRECISION_HINT": "f32"})
                print("[vad] Silero ativo")
            except Exception as e:
                _modelo["erro"] = f"{type(e).__name__}: {e}"
                print(f"[vad] Silero indisponível, sem filtro de voz: {_modelo['erro']}")
        return _modelo["pronto"]


def erro() -> str | None:
    return _modelo["erro"]


def probabilidades(audio: "np.ndarray") -> "np.ndarray | None":
    """Probabilidade de voz por quadro de um áudio a 16 kHz (o último quadro completado com zeros);
    None se o Silero não está disponível ou falhou."""
    pronto = _carregar()
    if pronto is None:
        return None
    try:
        falta = -len(audio) % QUADRO
        x = np.concatenate([np.asarray(audio, np.float32), np.zeros(falta, np.float32)])
        req = pronto.create_infer_request()
        estado, antes = np.zeros((2, 1, 128), np.float32), np.zeros(_ANTES, np.float32)
        sr = np.array(SR, np.int64)
        p = np.zeros(len(x) // QUADRO, np.float32)
        for i in range(len(p)):
            quadro = x[i * QUADRO:(i + 1) * QUADRO]
            saida = req.infer({"input": np.concatenate([antes, quadro])[None, :], "state": estado, "sr": sr})
            p[i] = saida[0][0, 0]
            estado = np.array(saida[1], np.float32)
            antes = quadro[-_ANTES:].copy()
        return p
    except Exception as e:
        print(f"[vad] Silero falhou, sem filtro de voz: {type(e).__name__}: {e}")
        return None


def firmes(p: "np.ndarray", ini_s: float = 0.0, fim_s: float = 1e9) -> int:
    """Quantos quadros firmes há entre os dois instantes."""
    a, b = max(0, int(ini_s * SR) // QUADRO), -(-int(fim_s * SR) // QUADRO)
    return int((p[a:b] >= FIRME).sum())


# ── Uma janela no Whisper ─────────────────────────────────────────────────────
def _trechos(res, txt: str, dur: float) -> list:
    """[(início, fim, texto)] de uma janela: pelos chunks do Whisper ou, sem eles, o texto inteiro."""
    chunks = getattr(res, "chunks", None)
    if not chunks:
        return [(0.0, dur, txt)] if txt else []
    saida = []
    for c in chunks:
        if not (c.text or "").strip():
            continue
        ini, fim = float(c.start_ts), float(getattr(c, "end_ts", -1.0))
        saida.append((ini, fim if fim > ini else dur, c.text.strip()))   # o Whisper às vezes não fecha o trecho
    return saida


def ha_voz(p: "np.ndarray", ini_s: float = 0.0, fim_s: float = 1e9) -> bool:
    """True se há algum quadro de voz (mesmo sem certeza) entre os dois instantes."""
    a, b = max(0, int(ini_s * SR) // QUADRO), -(-int(fim_s * SR) // QUADRO)
    return bool((p[a:b] >= VOZ).any())


def _sem_contexto(tr, pipe, cfg, window: "np.ndarray") -> tuple:
    """A tentativa a mais, sem contexto. Se ela falhar, vale o que já havia: não derruba a transcrição."""
    cfg.initial_prompt = ""
    try:
        return tr._generate_sem_loop(pipe, cfg, window)
    except Exception as e:
        print(f"[vad] tentativa sem contexto falhou: {type(e).__name__}: {e}")
        return None, ""


def ouvir(tr, pipe, cfg, window: "np.ndarray") -> tuple:
    """Uma janela no Whisper → (falas, contexto).

    `falas`: [(início na janela, texto)], ou None se a janela com voz caiu em laço de todo jeito.
    `contexto`: os textos que a 0.3.3 levaria para a janela seguinte, ou None se ela descartaria a
    janela e zeraria o contexto. O que se tira ou se refaz aqui **não** muda o contexto: uma janela
    mexida não muda o texto das outras."""
    proprio = getattr(pipe, "ouvir", None)                  # outro transcritor (`nano.Nano`)
    if proprio is not None:
        return proprio(tr, cfg, window)
    prompt = cfg.initial_prompt
    try:
        res, txt = tr._generate_sem_loop(pipe, cfg, window)
        if res is None:                                     # a 0.3.3 descartaria a janela
            return _sair_do_laco(tr, pipe, cfg, window, prompt), None
        trechos = _trechos(res, txt, len(window) / SR)
        contexto = [t for _, _, t in trechos]
        return _julgar(tr, pipe, cfg, window, trechos, txt, bool(prompt)), contexto
    finally:
        cfg.initial_prompt = prompt


def _vazio(texto: str, cfg) -> bool:
    """Nada, outra escrita ou só enchimento, na língua da transcrição."""
    return so_enchimento(na_escrita(texto, str(getattr(cfg, "language", "") or "").strip("<|>")))


def _sair_do_laco(tr, pipe, cfg, window: "np.ndarray", prompt: str) -> "list | None":
    """As falas de uma janela em laço: tenta sem contexto; None pede o aviso, [] é laço em ruído."""
    if tr._cancel.is_set():
        return None
    p = probabilidades(window)
    if p is not None and not ha_voz(p):
        return []
    res, txt = _sem_contexto(tr, pipe, cfg, window) if prompt else (None, "")
    if res is None:
        return None
    falas = _julgar(tr, pipe, cfg, window, _trechos(res, txt, len(window) / SR), txt, False)
    lingua = str(getattr(cfg, "language", "") or "").strip("<|>")
    return falas if any(na_escrita(t, lingua).strip() for _, t in falas) else None   # voltou nada: avisa


def _julgar(tr, pipe, cfg, window: "np.ndarray", trechos: list, txt: str, pode_refazer: bool) -> list:
    """[(início, texto)] do que fica: o Silero só é consultado quando há algo vazio para julgar."""
    tudo = [(i, t) for i, _, t in trechos]
    if not (_vazio(txt, cfg) or any(_vazio(t, cfg) for _, t in tudo)):
        return tudo
    p = probabilidades(window)
    if p is None:
        return tudo
    dur = len(window) / SR
    if pode_refazer and _vazio(txt, cfg) and firmes(p) >= MIN_FIRMES and not tr._cancel.is_set():
        outro, outro_txt = _sem_contexto(tr, pipe, cfg, window)   # há voz: o contexto pode ser o culpado
        if outro is not None and not _vazio(outro_txt, cfg):
            trechos = _trechos(outro, outro_txt, dur)
    falas = []
    for ini, fim, texto in trechos:
        # horário além do fim da janela: procura voz na janela inteira
        de, ate = (ini - FOLGA_S, fim + FOLGA_S) if ini < dur else (0.0, dur)
        if not _vazio(texto, cfg) or ha_voz(p, de, ate):
            falas.append((ini, texto))
    return falas


# ── Corte por volume ──────────────────────────────────────────────────────────
_QUADRO_VOLUME_S = 0.03


def segmentar_por_vad(audio: "np.ndarray", sr: int = SR, sil_s: float = 0.8,
                      max_s: float = 28.0, min_s: float = 0.3) -> list:
    """Segmentos por energia [(ini, fim)] em amostras: quem decide as janelas do Whisper.

    Limiar adaptativo (piso = percentil 20 da energia dos quadros de 30 ms; voz = max(piso × 3, 0.0035)):
    um limiar fixo não sobrevive a mudança de ambiente/microfone. `max_s` força a partição: acima de 30 s
    o Whisper trunca sem aviso."""
    quadro = int(_QUADRO_VOLUME_S * sr)
    nq = len(audio) // quadro
    if nq == 0:
        return []
    e = np.array([np.sqrt(np.mean(audio[i*quadro:(i+1)*quadro] ** 2)) for i in range(nq)])
    piso = max(float(np.percentile(e, 20)), 1e-5)
    alto = e >= max(piso * 3.0, 0.0035)
    min_sil = max(1, int(sil_s / _QUADRO_VOLUME_S))
    segs, ini, ult, sil = [], None, None, 0
    for i, v in enumerate(alto):
        if v:
            if ini is None:
                ini = i
            ult, sil = i, 0
        elif ini is not None:
            sil += 1
            if sil >= min_sil:
                segs.append((ini*quadro, (ult+1)*quadro))
                ini = None
    if ini is not None:
        segs.append((ini*quadro, (ult+1)*quadro))
    out = []
    for s, t in segs:
        if t - s < int(min_s * sr):
            continue
        while t - s > int(max_s * sr):
            out.append((s, s + int(max_s * sr)))
            s += int(max_s * sr)
        out.append((s, t))
    return out


def agrupar_segmentos(segs: list, sr: int, alvo_s: float) -> list:
    """Junta segmentos consecutivos até somar `alvo_s` de voz (0 = cada um sozinho)."""
    if alvo_s <= 0:
        return [[s] for s in segs]
    grupos, atual, acc = [], [], 0.0
    for s, t in segs:
        atual.append((s, t))
        acc += (t - s) / sr
        if acc >= alvo_s:
            grupos.append(atual)
            atual, acc = [], 0.0
    if atual:
        grupos.append(atual)
    return grupos


_MARCA = {"en": ("part not transcribed", "to"), "pl": ("fragment bez transkrypcji", "do")}


def aviso(cfg=None) -> str:
    """A marca sem horário, para quando só um pedaço da janela se perdeu (o horário vai na linha dele)."""
    lingua = str(getattr(cfg, "language", "") or "").strip("<|>")
    return f"[{_MARCA.get(lingua, ('trecho não transcrito', 'a'))[0]}]"


def marca(ini_s: float, fim_s: float, cfg=None) -> str:
    """O aviso no lugar da janela que caiu em laço em todas as tentativas, na língua da transcrição."""
    a, b = int(ini_s), int(fim_s + 0.999)
    lingua = str(getattr(cfg, "language", "") or "").strip("<|>")
    rotulo, ate = _MARCA.get(lingua, ("trecho não transcrito", "a"))
    return f"[{rotulo}, {a // 60:02d}:{a % 60:02d} {ate} {b // 60:02d}:{b % 60:02d}]"
