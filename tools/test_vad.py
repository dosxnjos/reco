"""Teste sem hardware do detector de voz (`vad.py`) e do que o `reco.py` faz com ele, com Whisper falso.

Áudio sintético e texto inventado (nenhuma gravação de ninguém). Casos: histerese e folga; o que só o volume
aceita vira pedaço duvidoso; enchimento conhecido sai e fala fica; laço refaz sem contexto antes de descartar e,
se ainda cair, o texto avisa o trecho; ao vivo o corte acompanha a cauda aparada; sem o modelo, volta o corte por
volume.

    python tools/test_vad.py   →  última linha "detector de voz: falhas 0" (saída 0)
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # console cp1252 (ARMADILHAS 19/08)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reco                                       # noqa: E402
import vad                                        # noqa: E402

SR, Q = 16000, vad.QUADRO
FALHAS: list[str] = []


def checa(ok: bool, nome: str, detalhe: str = "") -> None:
    print(f"[{'ok' if ok else 'FALHOU'}] {nome}{(': ' + detalhe) if detalhe else ''}")
    if not ok:
        FALHAS.append(nome)


def probs(*partes: tuple[float, float]) -> np.ndarray:
    """(segundos, probabilidade) → um vetor por quadro."""
    return np.concatenate([np.full(int(s * SR / Q), p, np.float32) for s, p in partes])


def seno(segundos: float, amp: float = 0.1) -> np.ndarray:
    t = np.arange(int(segundos * SR)) / SR
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class Pipe:
    """Devolve `respostas(prompt, temperatura)` e registra as chamadas."""

    def __init__(self, respostas):
        self.respostas, self.chamadas = respostas, []

    def generate(self, window, cfg):
        self.chamadas.append((cfg.initial_prompt, cfg.temperature))
        txt = self.respostas(cfg.initial_prompt, cfg.temperature)
        return SimpleNamespace(texts=[txt], chunks=None)


def cfg_falso(prompt: str = ""):
    return SimpleNamespace(initial_prompt=prompt, do_sample=False, temperature=1.0)


def canal_lote(pipe, audio, voz):
    """`_transcribe_channel` real com o detector fingido: `voz` é o que o Silero «ouviu»."""
    tr = reco.OVTranscriber()
    tr._key = ("falso", "GPU")
    original = vad.detectar
    vad.detectar = lambda a: voz
    try:
        return tr._transcribe_channel(pipe, cfg_falso(), audio, 0, 1, None)[0]
    finally:
        vad.detectar = original


LACO = "sim não sim não sim não sim não sim não sim não sim não sim não sim não sim não"


def pecas() -> None:
    seg = vad.trechos(probs((1, 0), (1, 0.9), (0.4, 0.25), (1, 0.9), (2, 0), (1, 0.3), (1, 0)), 10 * SR)
    checa(len(seg) == 1, "histerese: queda curta não parte a fala e 0,30 sozinho não abre trecho", str(seg))
    checa(abs(seg[0][0] / SR - 0.75) < 0.05 and abs(seg[0][1] / SR - 3.65) < 0.07, "folga de 0,25 s nas bordas")
    longo = vad.trechos(probs((70, 0.9)), 70 * SR)
    checa(all(t - s <= 28 * SR for s, t in longo) and sum(t - s for s, t in longo) >= 69.9 * SR,
          "trecho longo se parte em até 28 s sem perder amostra")

    firme, frouxo = vad.trechos(probs((1, 0.9)), SR), vad.trechos(probs((1, 0.5)), SR)
    checa(not vad.fraco(firme) and vad.fraco(frouxo), "grupo sem voz firme é duvidoso")
    checa([d for _, d in vad.planejar([], frouxo, 3.0)] == [True] and [d for _, d in vad.planejar([], frouxo, 0)] == [True]
          and [d for _, d in vad.planejar([], firme, 3.0)] == [False], "a marca de voz fraca passa pelo agrupamento")
    antes = vad.plano_espera([(0, 2 * SR), (5 * SR, 15 * SR)], [(5 * SR, 15 * SR)], 15 * SR)
    checa([d for _, d in antes] == [True, False], "espera ao vivo sai na ordem do áudio", str(antes))

    vol = [(0, 10 * SR), (12 * SR, 13 * SR)]
    voz = [(3 * SR, 5 * SR), (int(5.5 * SR), 9 * SR)]
    checa(vad.duvidosos(vol, voz) == [(0, 3 * SR), (9 * SR, 10 * SR), (12 * SR, 13 * SR)],
          "o que só o volume aceita vira pedaço duvidoso (de 1 s para cima)")
    plano = vad.planejar(vol, voz, 3.0)
    checa([d for _, d in plano] == [True, False, True] and len(plano[2][0]) == 2,
          "plano em ordem do áudio, duvidosos vizinhos numa chamada só", str(plano))
    muitos = vad.juntar_duvidosos([([(i * 20 * SR, (i * 20 + 10) * SR)], True) for i in range(5)])
    checa([len(g) for g, _ in muitos] == [2, 2, 1], "a chamada juntada não passa de 28 s", str(muitos))
    checa(vad.planejar(vol, None, 3.0) == [(g, False) for g in vad.agrupar_segmentos(vol, SR, 3.0)],
          "sem Silero o plano é o corte por volume de sempre")
    checa(vad.plano_espera([], None, 100) == [([(0, 100)], False)] and vad.plano_espera([], [], 100) == [],
          "espera ao vivo: sem Silero vai a cauda; com ele e sem voz nem volume, nada")

    for txt in ("E aí", "Obrigado. Obrigado.", " Thank you. ", "Tchau, tchau!",
                "Legendas pela comunidade Amara.org"):
        checa(vad.so_enchimento(txt), f"enchimento sai: {txt!r}")
    for txt in ("E aí ele confirmou o pedido", "Obrigado, segue o número 42", "Sim.", "Não.", "Да, конечно"):
        checa(not vad.so_enchimento(txt), f"fala fica: {txt!r}")


def laco() -> None:
    tr = reco.OVTranscriber()
    pipe = Pipe(lambda prompt, temp: LACO if prompt else "frase boa sem contexto")
    res, txt = tr._generate_sem_loop(pipe, cfg_falso("contexto preso"), seno(1))
    checa(txt == "frase boa sem contexto" and len(pipe.chamadas) == 5,
          "laço com contexto: refaz sem ele antes de descartar", f"{len(pipe.chamadas)} chamadas")

    pipe = Pipe(lambda prompt, temp: LACO)
    res, txt = tr._generate_sem_loop(pipe, cfg_falso("contexto"), seno(1))
    checa(res is None and len(pipe.chamadas) == 8, "laço sempre: desiste depois das duas rodadas",
          f"{len(pipe.chamadas)} chamadas")

    audio = np.concatenate([np.zeros(SR, np.float32), seno(5), np.zeros(SR, np.float32)])
    segs = canal_lote(Pipe(lambda prompt, temp: LACO), audio, [(SR, 6 * SR)])
    checa([t for _, t in segs] == ["[trecho não transcrito, 00:01 a 00:06]"], "laço sem saída avisa no texto",
          str(segs))


def sem_voz() -> None:
    audio = np.concatenate([np.zeros(SR, np.float32), seno(4), np.zeros(2 * SR, np.float32)])
    pipe = Pipe(lambda prompt, temp: "E aí")
    checa(canal_lote(pipe, audio, []) == [] and len(pipe.chamadas) == 1,
          "recusado pelo Silero e enchimento: tenta uma vez, sem contexto, e não entra", str(pipe.chamadas))
    pipe = Pipe(lambda prompt, temp: LACO)
    checa(canal_lote(pipe, audio, []) == [] and len(pipe.chamadas) == 1,
          "pedaço duvidoso em laço: uma tentativa só, sem aviso", f"{len(pipe.chamadas)} chamadas")
    pipe = Pipe(lambda prompt, temp: "número quarenta e dois")
    checa([t for _, t in canal_lote(pipe, audio, [])] == ["número quarenta e dois"],
          "recusado pelo Silero com fala: não some calado")
    pipe = Pipe(lambda prompt, temp: "não deveria rodar")
    checa(canal_lote(pipe, np.zeros(60 * SR, np.float32), []) == [] and not pipe.chamadas,
          "silêncio com Silero não cai na janela cega")


def ao_vivo() -> None:
    if not vad.disponivel():
        checa(False, "modelo do Silero carrega", str(vad.erro()))
        return
    rng = np.random.default_rng(1)
    audio = (rng.standard_normal(12 * SR) * 0.05).astype(np.float32)
    inteiro = vad.probabilidades(audio)
    fluxo = vad.Fluxo()
    pedacos = np.concatenate([fluxo.alimentar(audio[i:i + 3200]) for i in range(0, len(audio), 3200)])
    checa(len(pedacos) == len(audio) // Q and np.allclose(pedacos, inteiro[:len(pedacos)], atol=1e-5),
          "aos pedaços dá a mesma probabilidade do áudio inteiro")

    canal = vad.Canal()
    canal._fluxo = SimpleNamespace(alimentar=lambda x: probs((2, 0), (2, 0.9), (2, 0), (2, 0.9), (2, 0)))
    canal.alimentar(audio)
    antes = canal.detectar(0, 10 * SR)
    base = antes[0][1] + 100                        # cauda aparada fora da borda de um quadro
    depois = canal.detectar(base, 10 * SR - base)
    checa(len(antes) == 2 and len(depois) == 1 and abs((depois[0][0] + base) - antes[1][0]) <= Q,
          "cauda aparada: o trecho fica no mesmo lugar da gravação", f"{antes} {depois}")


def sem_modelo() -> None:
    antes, caminho = dict(vad._modelo), vad.MODELO
    vad._modelo.update(pronto=None, erro=None)
    vad.MODELO = "assets/vad/nao_existe.onnx"
    try:
        checa(vad.detectar(seno(1)) is None and vad.erro(), "sem o arquivo do modelo: None, com o motivo")
        checa(vad.Canal().detectar(0, SR) is None, "ao vivo sem modelo: corte por volume")
    finally:
        vad.MODELO = caminho
        vad._modelo.update(antes)


def main() -> int:
    for caso in (pecas, laco, sem_voz, ao_vivo, sem_modelo):
        caso()
    print(f"detector de voz: falhas {len(FALHAS)}")
    return 1 if FALHAS else 0


if __name__ == "__main__":
    sys.exit(main())
