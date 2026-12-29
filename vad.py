"""Onde há voz: detector Silero (0.3.4) e a régua do que sobra.

Fora do `reco.py` porque ele não cresce (trava `tools/tamanho.json`); o `reco.py` importa daqui.

Por quê: o corte por volume chama ruído de voz. O Whisper inventa frase em cima dele («E aí»,
«Obrigado»), o contexto carrega a invenção para o trecho seguinte e a janela vira laço. O Silero
(`assets/vad/`, MIT) separa voz de ruído e roda no OpenVINO, que já vai no app, na CPU.

Sem o Silero (arquivo faltando, erro ao carregar ou ao rodar) tudo volta ao corte por volume:
`detectar()` devolve None e quem chama segue pelo caminho antigo.
Prova sem hardware: `python tools/test_vad.py`.
"""
import re
import sys
import threading
import unicodedata
from pathlib import Path

import numpy as np

SR = 16000
QUADRO = 512                # amostras por probabilidade (32 ms)
_ANTES = 64                 # amostras do quadro anterior que o modelo também lê
LIMIAR = 0.35               # entra em voz; 0,5 perdia fala baixa (medido em 28/12/2026)
LIMIAR_SAIDA = 0.20         # só sai da voz abaixo disto (histerese)
SIL_S = 0.8                 # silêncio que fecha um trecho
MIN_S = 0.25                # trecho de voz menor que isto é estalo
FOLGA_S = 0.25              # sobra em cada borda (consoante fraca no começo e no fim)
MAX_S = 28.0                # acima de 30 s o Whisper trunca sem aviso
FIRME = 0.8                 # quadro em que o Silero tem certeza
MIN_FIRMES = 10             # grupo com menos quadros firmes (0,3 s) é duvidoso: medido em 29/12, fala
                            # real tem 29 ou mais e o «E aí» inventado em cima de estalo, quase sempre 0
CORTE_S = 8.0               # trecho longo se corta no quadro mais quieto dos últimos N s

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
                print(f"[vad] Silero indisponível, corte por volume: {_modelo['erro']}")
        return _modelo["pronto"]


def disponivel() -> bool:
    return _carregar() is not None


def erro() -> str | None:
    return _modelo["erro"]


class Fluxo:
    """Probabilidade de voz, quadro a quadro, de um áudio que chega aos pedaços: guarda o estado
    do modelo e o resto que não fechou um quadro. Uma instância por canal."""

    def __init__(self):
        pronto = _carregar()
        if pronto is None:
            raise RuntimeError(erro())
        self._req = pronto.create_infer_request()
        self._estado = np.zeros((2, 1, 128), np.float32)
        self._antes = np.zeros(_ANTES, np.float32)
        self._resto = np.zeros(0, np.float32)

    def alimentar(self, audio: "np.ndarray") -> "np.ndarray":
        """Probabilidades dos quadros que fecharam com este pedaço (pode ser vazio)."""
        x = np.concatenate([self._resto, np.asarray(audio, np.float32)])
        n = len(x) // QUADRO
        p = np.zeros(n, np.float32)
        sr = np.array(SR, np.int64)
        for i in range(n):
            quadro = x[i * QUADRO:(i + 1) * QUADRO]
            entrada = np.concatenate([self._antes, quadro])[None, :]
            saida = self._req.infer({"input": entrada, "state": self._estado, "sr": sr})
            p[i] = saida[0][0, 0]
            self._estado = np.array(saida[1], np.float32)
            self._antes = quadro[-_ANTES:].copy()
        self._resto = x[n * QUADRO:]
        return p


def probabilidades(audio: "np.ndarray") -> "np.ndarray":
    """Áudio inteiro a 16 kHz → probabilidade de voz por quadro (o último completado com zeros)."""
    falta = -len(audio) % QUADRO
    return Fluxo().alimentar(np.concatenate([audio, np.zeros(falta, np.float32)]))


class Trecho(tuple):
    """(ini, fim) em amostras, mais quantos quadros de voz firme há dentro."""

    def __new__(cls, ini: int, fim: int, fortes: int):
        t = super().__new__(cls, (ini, fim))
        t.fortes = fortes
        return t


def fraco(grupo: list) -> bool:
    """True se o grupo quase não tem voz firme: estalos e ruído que passaram do limiar. Sem a conta
    (corte por volume) não se julga."""
    return sum(getattr(t, "fortes", MIN_FIRMES) for t in grupo) < MIN_FIRMES


def trechos(p: "np.ndarray", n_amostras: int, max_s: float = MAX_S) -> list:
    """Das probabilidades, os trechos de voz [(ini, fim)] em amostras, com histerese e folga."""
    cruas, ini, ult = [], None, 0
    for i, v in enumerate(p):
        if ini is None:
            if v >= LIMIAR:
                ini, ult = i, i
        elif v >= LIMIAR_SAIDA:
            ult = i
        elif (i - ult) * QUADRO / SR >= SIL_S:
            cruas.append((ini, ult))
            ini = None
    if ini is not None:
        cruas.append((ini, ult))

    folga, juntos = int(FOLGA_S * SR), []
    for a, b in cruas:
        if (b + 1 - a) * QUADRO < MIN_S * SR:
            continue
        s, t = max(0, a * QUADRO - folga), min(n_amostras, (b + 1) * QUADRO + folga)
        if juntos and s <= juntos[-1][1]:
            juntos[-1] = (juntos[-1][0], t)
        elif t > s:
            juntos.append((s, t))

    saida, teto, janela = [], int(max_s * SR), int(CORTE_S * SR)
    for s, t in juntos:
        while t - s > teto:
            de, ate = (s + teto - janela) // QUADRO, min((s + teto) // QUADRO, len(p))
            corte = (de + int(np.argmin(p[de:ate]))) * QUADRO if ate > de else s + teto
            saida.append((s, corte))
            s = corte
        saida.append((s, t))
    return [Trecho(s, t, int((p[s // QUADRO:-(-t // QUADRO)] >= FIRME).sum())) for s, t in saida]


def detectar(audio: "np.ndarray") -> list | None:
    """Os trechos de voz pelo Silero; None se ele não está disponível ou falhou."""
    if not disponivel():
        return None
    try:
        return trechos(probabilidades(audio), len(audio))
    except Exception as e:
        print(f"[vad] Silero falhou, corte por volume: {type(e).__name__}: {e}")
        return None


# ── Ao vivo ───────────────────────────────────────────────────────────────────
class Canal:
    """Voz de um canal ao vivo: o áudio entra uma vez só e a cauda do `LiveTranscriber` é aparada por fora;
    as posições são contadas desde o começo da gravação para as duas não se desencontrarem."""

    def __init__(self):
        self._fluxo = Fluxo() if disponivel() else None
        self._p = np.zeros(0, np.float32)
        self._q0 = 0                        # quadro absoluto de `_p[0]`

    def alimentar(self, audio: "np.ndarray") -> None:
        if self._fluxo is None:
            return
        try:
            self._p = np.concatenate([self._p, self._fluxo.alimentar(audio)])
        except Exception as e:
            print(f"[vad] Silero falhou ao vivo, corte por volume: {type(e).__name__}: {e}")
            self._fluxo = None

    def detectar(self, base: int, n: int) -> list | None:
        """Trechos de voz da cauda que começa na amostra absoluta `base` e tem `n` amostras; None sem Silero."""
        if self._fluxo is None:
            return None
        q = -(-base // QUADRO)              # primeiro quadro inteiro dentro da cauda
        if q > self._q0:
            self._p, self._q0 = self._p[q - self._q0:], q
        desvio = self._q0 * QUADRO - base
        return [Trecho(x[0] + desvio, x[1] + desvio, x.fortes) for x in trechos(self._p, n - desvio)]


# ── Corte por volume (o caminho sem Silero) e a sobra dele ────────────────────
_QUADRO_VOLUME_S = 0.03
MIN_DUVIDOSO_S = 1.0        # sobra menor que isto, que o volume aceita e o Silero não, não se tenta
JUNTA_S = 28.0              # teto de áudio de uma chamada de duvidosos juntados (janela do Whisper: 30 s)
_ENCHIMENTO = re.compile(
    r"\b(?:e ai|muito obrigad[oa]|obrigad[oa]|tchau|valeu|ate a proxima|um abraco|um beijo|beijos?|"
    r"legendas? (?:pela|por) [\w ]*amara org|legendas?|inscreva se no canal|thank you(?: for watching)?|"
    r"thanks(?: for watching)?|you|bye)\b")


def segmentar_por_vad(audio: "np.ndarray", sr: int = SR, sil_s: float = SIL_S,
                      max_s: float = MAX_S, min_s: float = 0.3) -> list:
    """Segmentos por energia [(ini, fim)] em amostras: o caminho quando não há Silero.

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
    for seg in segs:
        s, t = seg
        atual.append(seg)           # o próprio objeto: o Trecho leva os quadros firmes (`fraco`)
        acc += (t - s) / sr
        if acc >= alvo_s:
            grupos.append(atual)
            atual, acc = [], 0.0
    if atual:
        grupos.append(atual)
    return grupos


def duvidosos(volume: list, voz: list, sr: int = SR, min_s: float = MIN_DUVIDOSO_S) -> list:
    """Os pedaços que o corte por volume aceita e o Silero recusa (de `min_s` para cima). Não somem
    calados: quem chama tenta cada um sem contexto e só guarda o que não for enchimento."""
    sobra, minimo = [], int(min_s * sr)
    for s, t in volume:
        for a, b in voz:
            if b <= s or a >= t:
                continue
            if a - s >= minimo:
                sobra.append((s, a))
            s = b
        if t - s >= minimo:
            sobra.append((s, t))
    return sobra


def planejar(volume: list, voz: list | None, alvo_s: float, sr: int = SR) -> list:
    """[(grupo, duvidoso)] na ordem do áudio. Sem Silero (`voz` None): os grupos do corte por volume,
    como sempre. Com ele: os grupos de voz (duvidoso o que quase não tem voz firme) e, um a um, os
    pedaços que ele recusou."""
    if voz is None:
        return [(g, False) for g in agrupar_segmentos(volume, sr, alvo_s)]
    plano = [(g, fraco(g)) for g in agrupar_segmentos(voz, sr, alvo_s)]
    plano += [([p], True) for p in duvidosos(volume, voz, sr)]
    return juntar_duvidosos(sorted(plano, key=lambda item: item[0][0][0]), sr)


def juntar_duvidosos(plano: list, sr: int = SR, max_s: float = JUNTA_S) -> list:
    """Duvidosos vizinhos (sem voz boa no meio) vão numa chamada só, até `max_s` de áudio. Cada chamada
    ao Whisper custa uma janela inteira: um a um, o ruído de fundo multiplicava o tempo."""
    saida, soma = [], 0
    for grupo, duvidoso in plano:
        n = sum(t - s for s, t in grupo)
        if duvidoso and saida and saida[-1][1] and soma + n <= max_s * sr:
            saida[-1] = (saida[-1][0] + grupo, True)
            soma += n
        else:
            saida.append((grupo, duvidoso))
            soma = n
    return saida


def plano_espera(volume: list, voz: list | None, n: int) -> list:
    """O corte por tempo de espera do ao vivo: a cauda de `n` amostras sai inteira, num grupo só."""
    if voz is None:
        return [(volume or [(0, n)], False)]
    plano = [(voz, fraco(voz))] if voz else []
    plano += [([p], True) for p in duvidosos(volume, voz)]
    return juntar_duvidosos(sorted(plano, key=lambda item: item[0][0][0]))


def so_enchimento(texto: str) -> bool:
    """True se o texto é só frase que o Whisper inventa em cima de ruído (ou vazio)."""
    limpo = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    limpo = " ".join(re.sub(r"[\W_]+", " ", limpo).split())    # outro alfabeto é fala, não vazio
    return not _ENCHIMENTO.sub("", limpo).strip()


def marca(ini_s: float, fim_s: float) -> str:
    """O aviso no lugar da janela que caiu em laço em todas as tentativas."""
    a, b = int(ini_s), int(fim_s + 0.999)
    return f"[trecho não transcrito, {a // 60:02d}:{a % 60:02d} a {b // 60:02d}:{b % 60:02d}]"
