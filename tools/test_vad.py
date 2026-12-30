"""Teste sem hardware e sem Whisper do corte por volume e do julgamento do Silero (`vad.py`).

Áudio sintético e texto inventado (nenhuma gravação de ninguém). A regra que o teste guarda: o Silero **não**
corta o áudio nem muda o contexto. Sobre a janela pronta ele só (a) tira enchimento sem voz, (b) refaz sem
contexto a janela com voz que só voltou enchimento e (c) recupera a janela em laço. Cada um saiu de uma causa
medida em 30/12/2026: a primeira 0.3.4 cortava pelo Silero e, por isso, partia frase (a ponta ia sozinha, sem
contexto, e sumia calada), mudava o texto das janelas vizinhas (inventava) e julgava o microfone antes do
antieco.

    python tools/test_vad.py   →  última linha "detector de voz: falhas 0" (saída 0)
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # console cp1252 (ARMADILHAS 19/08)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import antiloop                                   # noqa: E402
import reco                                       # noqa: E402
import vad                                        # noqa: E402

SR, Q = 16000, vad.QUADRO
FALHAS: list[str] = []
LACO = "sim não sim não sim não sim não sim não sim não sim não sim não sim não sim não"


def checa(ok: bool, nome: str, detalhe: str = "") -> None:
    print(f"[{'ok' if ok else 'FALHOU'}] {nome}{(': ' + detalhe) if detalhe else ''}")
    if not ok:
        FALHAS.append(nome)


def seno(segundos: float, amp: float = 0.1) -> np.ndarray:
    t = np.arange(int(segundos * SR)) / SR
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def silencio(segundos: float) -> np.ndarray:
    return np.zeros(int(segundos * SR), np.float32)


class Pipe:
    """`respostas(prompt, n)` devolve o texto ou a lista [(ini, fim, texto)] da n-ésima janela distinta."""

    def __init__(self, respostas):
        self.respostas, self.chamadas, self.janelas = respostas, [], []

    def generate(self, window, cfg):
        chave = (len(window), float(np.abs(window).sum()))
        if chave not in self.janelas:
            self.janelas.append(chave)
        self.chamadas.append((self.janelas.index(chave), cfg.initial_prompt, len(window)))
        r = self.respostas(cfg.initial_prompt, self.janelas.index(chave))
        if isinstance(r, str):
            return SimpleNamespace(texts=[r], chunks=None)
        return SimpleNamespace(texts=[], chunks=[SimpleNamespace(start_ts=a, end_ts=b, text=" " + t) for a, b, t in r])


def cfg_falso(prompt: str = ""):
    return SimpleNamespace(initial_prompt=prompt, do_sample=False, temperature=1.0, language="<|pt|>")


class Silero:
    """Finge o Silero: `voz` é a lista de (ini_s, fim_s) com voz firme dentro da janela."""

    def __init__(self, voz, nivel: float = 0.95):
        self.voz, self.nivel, self.chamadas = voz, nivel, 0

    def __enter__(self):
        self.original = vad.probabilidades

        def falso(audio):
            self.chamadas += 1
            if self.voz is None:
                return None
            p = np.zeros(-(-len(audio) // Q), np.float32)
            for a, b in self.voz:
                p[int(a * SR) // Q:int(b * SR) // Q] = self.nivel
            return p

        vad.probabilidades = falso
        return self

    def __exit__(self, *_):
        vad.probabilidades = self.original


def ouvir(pipe, voz, prompt: str = "", segundos: float = 6.0):
    tr = reco.OVTranscriber()
    cfg = cfg_falso(prompt)
    with Silero(voz) as s:
        falas, contexto = vad.ouvir(tr, pipe, cfg, seno(segundos))
    checa(cfg.initial_prompt == prompt, "o prompt do chamador volta como estava", repr(cfg.initial_prompt))
    return falas, contexto, s.chamadas


def canal(pipe, audio, voz=()):
    tr = reco.OVTranscriber()
    tr._key = ("falso", "GPU")
    with Silero(list(voz)):
        return tr._transcribe_channel(pipe, cfg_falso(), audio, 0, 1, None)[0]


def janela_a_janela() -> None:
    pipe = Pipe(lambda p, n: "o pedido foi confirmado")
    falas, ctx, silero = ouvir(pipe, [], "antes")
    checa(falas == [(0.0, "o pedido foi confirmado")] and ctx == ["o pedido foi confirmado"] and silero == 0
          and len(pipe.chamadas) == 1, "fala comum: uma chamada e o Silero nem roda")

    falas, ctx, _ = ouvir(Pipe(lambda p, n: "E aí."), [])
    checa(falas == [] and ctx == ["E aí."], "enchimento sem voz sai do texto, o contexto fica como na 0.3.3", str(ctx))
    falas, _, _ = ouvir(Pipe(lambda p, n: "Obrigado."), [(1, 2)])
    checa(falas == [(0.0, "Obrigado.")], "enchimento com voz fica")
    falas, _, _ = ouvir(Pipe(lambda p, n: "E aí."), None)
    checa(falas == [(0.0, "E aí.")], "sem Silero nada é julgado")

    pipe = Pipe(lambda p, n: "Obrigado." if p else "segue o número quarenta e dois")
    falas, ctx, _ = ouvir(pipe, [(1, 4)], "Obrigado. Obrigado.")
    checa(falas == [(0.0, "segue o número quarenta e dois")] and ctx == ["Obrigado."] and len(pipe.chamadas) == 2,
          "voz e só enchimento: refaz sem contexto; o contexto segue o da 0.3.3", f"{falas} {ctx}")
    pipe = Pipe(lambda p, n: "Obrigado." if p else "Tchau.")
    falas, _, _ = ouvir(pipe, [(1, 4)], "antes")
    checa(falas == [(0.0, "Obrigado.")], "se refeito também é enchimento, fica o primeiro")

    mistura = [(0.0, 2.0, "E aí"), (4.0, 6.0, "vamos fechar o pedido")]
    falas, ctx, _ = ouvir(Pipe(lambda p, n: mistura), [(4, 6)])
    checa([t for _, t in falas] == ["vamos fechar o pedido"] and ctx == ["E aí", "vamos fechar o pedido"],
          "janela mista: só o trecho de enchimento sem voz sai", str(falas))
    falas, _, _ = ouvir(Pipe(lambda p, n: mistura), [(2.2, 2.4), (4, 6)])
    checa(len(falas) == 2, "voz a menos de 0,5 s do horário do trecho conta como dele")
    falas, _, _ = ouvir(Pipe(lambda p, n: [(3.0, -1.0, "Tchau")]), [(5, 6)])
    checa(len(falas) == 1, "trecho sem fim vai até o fim da janela")


def laco() -> None:
    pipe = Pipe(lambda p, n: LACO if p else "frase boa sem contexto")
    falas, ctx, _ = ouvir(pipe, [(0, 6)], "contexto preso")
    checa(falas == [(0.0, "frase boa sem contexto")] and ctx is None and len(pipe.chamadas) == 5,
          "laço com contexto: recupera sem ele e zera o contexto, como a 0.3.3", f"{len(pipe.chamadas)} chamadas")
    pipe = Pipe(lambda p, n: LACO)
    falas, ctx, _ = ouvir(pipe, [(0, 6)], "contexto")
    checa(falas is None and ctx is None and len(pipe.chamadas) == 8, "laço sempre: desiste depois das duas rodadas")
    pipe = Pipe(lambda p, n: LACO)
    falas, _, _ = ouvir(pipe, [(0, 6)])
    checa(falas is None and len(pipe.chamadas) == 4, "sem contexto não há segunda rodada")

    audio = np.concatenate([silencio(1), seno(5), silencio(1)])
    segs = canal(Pipe(lambda p, n: LACO), audio, [(0, 4)])
    checa([t for _, t in segs] == ["[trecho não transcrito, 00:00 a 00:06]"], "laço com voz sem saída avisa no texto",
          str(segs))
    pipe = Pipe(lambda p, n: LACO)
    falas, ctx, _ = ouvir(pipe, [], "contexto")
    checa(falas == [] and ctx is None and len(pipe.chamadas) == 4,
          "laço em ruído: sem aviso e sem segunda rodada", f"{falas} {len(pipe.chamadas)}")
    for volta in ("", "ありがとう"):
        falas, _, _ = ouvir(Pipe(lambda p, n, v=volta: LACO if p else v), [(0, 4)], "contexto")
        checa(falas is None, "laço com voz que volta nada ou outra escrita também avisa", f"{volta!r} {falas}")
    checa(vad.marca(61, 65, cfg_falso()) == "[trecho não transcrito, 01:01 a 01:05]"
          and vad.marca(0, 2, SimpleNamespace(language="<|en|>")) == "[part not transcribed, 00:00 to 00:02]",
          "o aviso sai na língua da transcrição")


def bordas() -> None:
    for nivel, fica, nome in ((0.6, True, "voz sem certeza já segura o enchimento"),
                              (0.4, False, "abaixo de VOZ não conta como voz")):
        with Silero([(0, 6)], nivel):
            falas, _ = vad.ouvir(reco.OVTranscriber(), Pipe(lambda p, n: "Obrigado."), cfg_falso(), seno(6))
        checa(bool(falas) == fica, nome, str(falas))
    falas, _, _ = ouvir(Pipe(lambda p, n: [(29.0, 30.0, "Obrigado")]), [(0, 3)], segundos=3)
    checa(len(falas) == 1, "horário além do fim da janela: julga a janela inteira", str(falas))

    def quebra(prompt, n):
        if not prompt:
            raise RuntimeError("iGPU caiu")
        return "Obrigado."

    falas, _, _ = ouvir(Pipe(quebra), [(1, 4)], "antes")
    checa(falas == [(0.0, "Obrigado.")], "a tentativa a mais falhou: fica o primeiro texto", str(falas))


def mesmas_janelas() -> None:
    """O que provoca a perda: cortar em outro lugar. As janelas são as do corte por volume, com voz ou sem."""
    audio = np.concatenate([silencio(1), seno(4), silencio(2), seno(4, 0.2), silencio(2), seno(5, 0.3), silencio(2)])
    esperado = [sum(t - s for s, t in g) for g in
                vad.agrupar_segmentos(vad.segmentar_por_vad(audio, SR), SR, reco.ALVO_ACUMULO_S)]
    for nome, voz in (("sem voz", []), ("com voz", [(0, 1)])):
        pipe = Pipe(lambda p, n: f"fala de teste número {n}")
        canal(pipe, audio, voz)
        checa([c[2] for c in pipe.chamadas] == esperado and len(esperado) == 3,
              f"{nome}: uma chamada por grupo do volume, do mesmo tamanho", str([c[2] for c in pipe.chamadas]))
        checa([c[1] for c in pipe.chamadas] == ["", "fala de teste número 0",
                                                "fala de teste número 0 fala de teste número 1"],
              f"{nome}: o contexto encadeia como sempre")
    pipe = Pipe(lambda p, n: "E aí")
    segs = canal(pipe, audio, [])
    checa(segs == [] and [c[1] for c in pipe.chamadas] == ["", "E aí", "E aí E aí"],
          "enchimento tirado do texto continua no contexto: nenhuma janela seguinte muda", str(pipe.chamadas))


def ao_vivo() -> None:
    tr = reco.OVTranscriber()
    tr._key = ("falso", "GPU")
    tr._pipeline = lambda progresso: pipe
    tr._gen_cfg = lambda p, lang: cfg_falso()
    saiu: list = []
    vivo = reco.LiveTranscriber(tr)
    vivo._on_text = lambda quem, texto: saiu.append(texto)
    audio = seno(5)
    vivo._total_amostras["mic"] = len(audio)
    pipe = Pipe(lambda p, n: "E aí")
    with Silero([]):
        vivo._transcrever_grupo("mic", audio, [(0, len(audio))])
    checa(saiu == [] and vivo._contexto["mic"] == "E aí", "ao vivo: enchimento sem voz não aparece",
          str(vivo._contexto["mic"]))
    pipe = Pipe(lambda p, n: LACO if p else "frase boa")
    with Silero([(0, 5)]):
        vivo._transcrever_grupo("mic", audio, [(0, len(audio))])
    checa(saiu == ["frase boa"] and vivo._contexto["mic"] is None, "ao vivo: laço recuperado sem contexto", str(saiu))


def texto() -> None:
    for txt in ("E aí", "Obrigado. Obrigado.", " Thank you. ", "Tchau, tchau!",
                "Legendas pela comunidade Amara.org", "Obrigado por assistir ao vídeo.",
                "Muito obrigado por assistir."):
        checa(antiloop.so_enchimento(txt), f"é enchimento: {txt!r}")
    for txt in ("E aí ele confirmou o pedido", "Obrigado, segue o número 42", "Sim.", "Não.", "Да, конечно", "É aí."):
        checa(not antiloop.so_enchimento(txt), f"é fala: {txt!r}")

    saida = antiloop.sem_eco([(0, "a", "E aí."), (1, "a", "E aí,"), (2, "a", "e aí"), (3, "a", "E aí entendi")])
    checa([t for _, _, t in saida] == ["E aí.", "E aí,", "entendi"], "enchimento em trinca: ficam duas", str(saida))
    saida = antiloop.sem_eco([(0, "a", "E aí E aí E aí Entendi Entendi Entendi")])
    checa(saida[0][2] == "E aí E aí Entendi Entendi Entendi", "trinca de fala de verdade fica", saida[0][2])
    saida = antiloop.sem_eco([(0, "a", "Tchau."), (1, "b", "Tchau."), (2, "a", "Tchau.")])
    checa(len(saida) == 3, "fala de um e de outro não somam")


def silero_de_verdade() -> None:
    p = vad.probabilidades(seno(1.01))
    checa(p is not None and len(p) == -(-int(1.01 * SR) // Q) and float(p.max()) < vad.FIRME,
          "o modelo carrega e não chama um apito de voz firme", str(vad.erro()))
    antes, caminho = dict(vad._modelo), vad.MODELO
    vad._modelo.update(pronto=None, erro=None)
    vad.MODELO = "assets/vad/nao_existe.onnx"
    try:
        checa(vad.probabilidades(seno(1)) is None and vad.erro(), "sem o arquivo do modelo: None, com o motivo")
    finally:
        vad.MODELO = caminho
        vad._modelo.update(antes)


def main() -> int:
    for caso in (janela_a_janela, laco, bordas, mesmas_janelas, ao_vivo, texto, silero_de_verdade):
        caso()
    print(f"detector de voz: falhas {len(FALHAS)}")
    return 1 if FALHAS else 0


if __name__ == "__main__":
    sys.exit(main())
