"""Teste sem modelo, sem hardware e sem gravação do Cohere Nano com reserva Whisper (`nano.py`).

Nano, Whisper, Silero, download e áudio são falsos; o texto é inventado.

    python tools/test_nano.py   →  última linha "cohere nano: falhas 0" (saída 0)
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # console cp1252 (ARMADILHAS 19/08)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nano                                       # noqa: E402
import reco                                       # noqa: E402
import vad                                        # noqa: E402
from test_vad import LACO, Silero                 # noqa: E402

SR = 16000
FALHAS: list[str] = []
VOZ, RUIDO = [(1, 4)], []


def checa(ok: bool, nome: str, detalhe: str = "") -> None:
    print(f"[{'ok' if ok else 'FALHOU'}] {nome}{(': ' + detalhe) if detalhe else ''}")
    if not ok:
        FALHAS.append(nome)


def seno(segundos: float, amp: float = 0.1) -> np.ndarray:
    t = np.arange(int(segundos * SR)) / SR
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


class Whisper:
    def __init__(self, texto: str = "o whisper ouviu"):
        self.texto, self.prompts, self.linguas = texto, [], []

    def get_generation_config(self):
        return SimpleNamespace(initial_prompt="", do_sample=False, temperature=1.0, language="", task="",
                               return_timestamps=False)

    def generate(self, window, cfg):
        self.prompts.append(cfg.initial_prompt)
        self.linguas.append(cfg.language)
        return SimpleNamespace(texts=[self.texto], chunks=None)


class Runtime:
    """O `runtime` falso: devolve, a cada áudio, o próximo texto de `textos` (ou levanta a exceção dada)."""

    def __init__(self, *textos):
        self.textos, self.audios, self.atual = list(textos), 0, []

    def codificar(self, feats, n):
        self.audios += 1
        t = self.textos.pop(0) if len(self.textos) > 1 else self.textos[0]
        if isinstance(t, Exception):
            raise t
        self.atual = [*t.encode("utf-8"), None]
        return np.zeros((1, 1, 8), np.float32), np.ones((1, 1), np.int64)

    def passo(self, ids, emb, mascara, memoria):
        logits = np.zeros((1, ids.shape[1], 300), np.float32)
        prox = self.atual.pop(0)
        logits[0, -1, 299 if prox is None else prox] = 1.0       # um token por byte; 299 = fim
        return logits, memoria


class Vocab(nano.Vocabulario):
    def __init__(self):
        self.textos = {i: f"<0x{i:02X}>" for i in range(256)}
        self.textos[299] = "<|endoftext|>"
        self.ids = {t: i for i, t in self.textos.items()}
        self.fim = 299

    def prompt(self, lingua):
        return [1, 2, 3]


def pronto(runtime, whisper=None, abrir=None) -> nano.Nano:
    contas = {"reservas": 0}

    def abrir_reserva():
        contas["reservas"] += 1
        if abrir is not None:
            raise abrir
        return whisper

    n = nano.Nano(Path("."), abrir_reserva)
    n._runtime, n._vocab, n.contas = runtime, Vocab(), contas
    return n


def ouvir(n, voz, segundos: float = 6.0, audio=None, prompt: str = "contexto antigo", cancelar=False):
    tr = reco.OVTranscriber()
    if cancelar:
        tr.cancel()
    cfg = n.get_generation_config()
    cfg.initial_prompt = prompt
    with Silero(voz):
        falas, ctx = vad.ouvir(tr, n, cfg, seno(segundos) if audio is None else audio)
    checa(cfg.initial_prompt == prompt, "a config do chamador não muda")
    return falas, ctx


def janelas() -> None:
    n = pronto(Runtime("preço de março"), Whisper())
    falas, ctx = ouvir(n, VOZ)
    checa(falas == [(0.0, "preço de março")] and ctx == ["preço de março"] and n.contas["reservas"] == 0,
          "o Nano ouve a janela (com acento) e o Whisper nem carrega", f"{falas}")

    w = Whisper()
    n = pronto(Runtime(""), w)
    falas, ctx = ouvir(n, VOZ)
    checa(falas == [(0.0, "o whisper ouviu")] and ctx == ["o whisper ouviu"] and n.usos_da_reserva == 1
          and w.prompts == [""] and w.linguas == ["<|pt|>"], "vazio com voz: reserva, sem contexto, na língua", f"{falas}")

    n = pronto(Runtime(""), Whisper())
    falas, ctx = ouvir(n, RUIDO)
    checa(falas == [] and ctx == [] and n.contas["reservas"] == 0, "janela vazia em ruído: nada, sem Whisper")

    n = pronto(Runtime(""), Whisper("Þetta er það"))
    falas, ctx = ouvir(n, [(0, 0.15)])                              # ~5 quadros firmes: sobra de eco
    checa(falas == [] and ctx == [] and n.contas["reservas"] == 0, "vazio com um fiapo de voz: sem Whisper")

    n = pronto(Runtime(""), Whisper())
    falas, _ = ouvir(n, None)
    checa(n.contas["reservas"] == 1 and falas, "sem Silero, vazio vai à reserva")

    n = pronto(Runtime(RuntimeError("quebrou")), Whisper())
    falas, _ = ouvir(n, VOZ)
    checa(falas == [(0.0, "o whisper ouviu")], "erro do Nano: reserva")

    n = pronto(Runtime(LACO), Whisper())
    falas, _ = ouvir(n, VOZ)
    checa(falas == [(0.0, "o whisper ouviu")], "Nano em laço: reserva")

    falas, ctx = ouvir(pronto(Runtime("E aí."), Whisper()), RUIDO)
    checa(falas == [] and ctx == ["E aí."], "enchimento sem voz sai, como no Whisper")

    n = pronto(Runtime(""), abrir=OSError("sem internet"))
    falas, ctx = ouvir(n, VOZ)
    checa(falas is None and ctx is None, "reserva indisponível com voz: pede o aviso de trecho perdido")

    n = pronto(Runtime("nada disso"), Whisper())
    falas, _ = ouvir(n, VOZ, cancelar=True)
    checa(falas == [] and n._runtime.audios == 0 and n.contas["reservas"] == 0, "cancelado: não ouve nem carrega")


def longa() -> None:
    audio = seno(80)
    audio[int(30 * SR):int(30.3 * SR)] = 0
    pedacos = list(nano.partir(audio))
    checa([round(i, 1) for i, _ in pedacos][:2] == [0.0, 30.1] or abs(pedacos[1][0] - 30.15) < 0.2,
          "janela longa corta no ponto mais quieto", str([i for i, _ in pedacos]))
    checa(all(p.size <= 35 * SR for _, p in pedacos) and sum(p.size for _, p in pedacos) == audio.size,
          "nenhum pedaço passa de 35 s e nada se perde")
    n = pronto(Runtime("primeira parte", "", "terceira parte"), Whisper("a do meio"))
    falas, ctx = ouvir(n, VOZ, audio=audio)
    checa([t for _, t in falas][:2] == ["primeira parte", "a do meio"] and falas[1][0] == pedacos[1][0]
          and n.usos_da_reserva == 1, "só o pedaço vazio vai à reserva, no horário dele", str(falas))


def no_canal() -> None:
    """Pelo caminho de verdade do lote: mesmas janelas e horários do Whisper."""
    audio = np.concatenate([seno(4), np.zeros(2 * SR, np.float32), seno(4)])
    horarios = []
    for pipe in (Whisper("x"), pronto(Runtime("x"), Whisper())):
        tr = reco.OVTranscriber()
        tr._key = ("falso", "GPU")
        with Silero([(0, 4)]):
            horarios.append([i for i, _ in tr._transcribe_channel(pipe, pipe.get_generation_config(),
                                                                  audio, 0, 1, None)[0]])
    checa(horarios[0] == horarios[1] == [0.0, 6.0] or horarios[0] == horarios[1], "mesmos horários que o Whisper",
          str(horarios))


def download_e_troca() -> None:
    original = (nano.presente, nano.baixar, reco.OVTranscriber._abrir_whisper, reco.resolve_device)
    baixadas, abertos = [], []

    def sem_internet(pasta):
        baixadas.append(pasta)
        raise OSError("sem internet")

    def whisper_falso(self, size, device, progresso):
        abertos.append(size)
        return Whisper()

    nano.presente, nano.baixar = (lambda pasta: False), sem_internet
    reco.OVTranscriber._abrir_whisper, reco.resolve_device = whisper_falso, (lambda pref: "CPU")
    try:
        vivo = reco.OVTranscriber()
        vivo.set_model(nano.MODELO)
        checa(isinstance(vivo._pipeline(None), Whisper) and not baixadas,
              "ao vivo sem o modelo no disco: Whisper, sem baixar calado")
        abertos.clear()
        tr, avisos = reco.OVTranscriber(), []
        tr.set_model(nano.MODELO)
        pipe = tr._pipeline(avisos.append)
        checa(tr.nano.progresso is not None, "a reserva avisa o progresso de quem pediu")
        checa(isinstance(pipe, Whisper) and tr._key == (nano.RESERVA, "CPU") and abertos == [nano.RESERVA]
              and any("indisponível" in a for a in avisos), "sem internet na 1ª vez: Whisper turbo, com aviso",
              str(avisos))
        tr._pipeline(None)
        checa(len(baixadas) == 1 and len(abertos) == 1, "ao vivo sem internet não tenta baixar nem recarrega")
        tr._pipeline(avisos.append)
        checa(len(baixadas) == 2 and len(abertos) == 1, "a transcrição seguinte tenta baixar de novo")

        tr.set_model("large-v3-turbo")
        tr._pipeline(None)
        checa(tr.nano is None and tr._key == ("large-v3-turbo", "CPU"), "voltar ao Whisper solta o Nano")

        tr.set_model(nano.MODELO)
        nano.presente = lambda pasta: True
        original_vocab, nano.Vocabulario = nano.Vocabulario, (lambda pasta: Vocab())
        original_rt = nano.Nano.__init__.__defaults__
        nano.Nano.__init__.__defaults__ = (lambda pasta, nucleos: Runtime("oi"), 0)
        try:
            pipe = tr._pipeline(avisos.append)
            checa(isinstance(pipe, nano.Nano) and tr._key == (nano.MODELO, "CPU") and tr._pipeline(None) is pipe,
                  "trocar para o Nano usa o Nano e o guarda")
            nano.aplicar(tr, {"transcritor": "nano", "baixo_uso": True})
            menor = tr._pipeline(None)
            checa(menor is not pipe and menor.nucleos == nano.NUCLEOS_BAIXO_USO and pipe.nucleos == 0,
                  "marcar o baixo uso vale na transcrição seguinte, com menos núcleos")
        finally:
            nano.Vocabulario, nano.Nano.__init__.__defaults__ = original_vocab, original_rt
    finally:
        nano.presente, nano.baixar, reco.OVTranscriber._abrir_whisper, reco.resolve_device = original


def download_conferido() -> None:
    import huggingface_hub
    original = (huggingface_hub.snapshot_download, nano.ARQUIVOS)
    conteudo = {"a.bin": b"abc"}
    nano.ARQUIVOS = {"a.bin": (3, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")}
    pedido = {}

    def falso(repo, revision, local_dir, allow_patterns):
        pedido.update(revision=revision, allow=allow_patterns)
        Path(local_dir).mkdir(parents=True, exist_ok=True)
        for nome, dados in conteudo.items():
            (Path(local_dir) / nome).write_bytes(dados)

    huggingface_hub.snapshot_download = falso
    try:
        with tempfile.TemporaryDirectory() as d:
            pasta = Path(d) / "m"
            nano.baixar(pasta)
            checa(nano.presente(pasta) and pedido["revision"] == nano.REVISAO
                  and pedido["allow"] == ["a.bin", "LICENSE"], "baixa só o necessário, na revisão fixada")
            conteudo["a.bin"] = b"abd"
            pasta2 = Path(d) / "n"
            try:
                nano.baixar(pasta2)
                checa(False, "arquivo trocado é recusado")
            except RuntimeError:
                checa(not pasta2.exists(), "arquivo trocado é recusado e não vira modelo")
    finally:
        huggingface_hub.snapshot_download, nano.ARQUIVOS = original


def escolha_e_audio() -> None:
    checa(nano.escolhido({"model": "large-v3-turbo"}) == "large-v3-turbo"
          and nano.escolhido({"transcritor": "nano", "model": "large-v3-turbo"}) == nano.MODELO
          and reco._CFG_DEFAULTS["transcritor"] == "whisper", "o padrão segue o Whisper")
    feats, quadros = nano.caracteristicas(seno(2))
    checa(feats.shape[:2] == (1, 128) and feats.dtype == np.float32 and int(quadros[0]) == 200
          and np.isfinite(feats).all() and abs(float(feats[0, :, :200].mean())) < 1e-3, "características do áudio")
    checa(nano.decodificar(None, Vocab(), seno(0.05), "pt") == "", "menos de 100 ms: vazio, sem chamar o modelo")


def baixo_uso() -> None:
    tr = reco.OVTranscriber()
    for cfg, marcado in (({}, False), ({"baixo_uso": False}, False), ({"transcritor": "nano", "baixo_uso": True}, True)):
        nano.aplicar(tr, cfg)
        with nano.em_lote(tr):
            checa(tr.baixo_uso is marcado, f"baixo uso em {cfg}: {marcado}")
    checa(reco._CFG_DEFAULTS["baixo_uso"] is False, "o baixo uso nasce desmarcado")


def repeticao() -> None:
    laco = "vamos começar " + "pela lista de preços novos, " * 3
    checa(nano.repete(laco), "oração repetida 3 vezes é laço")
    for fala in ("Hoje não, hoje não, hoje não, hoje não.", "A loja abre às dez da manhã. A loja abre às dez da manhã.",
                 "Sim.", "", "um dois três quatro um dois três quatro",
                 "Pode deixar comigo, pode deixar comigo, pode deixar comigo.", "Vou ver isso, vou ver isso, vou ver isso."):
        checa(not nano.repete(fala), f"fala de verdade não é laço: {fala!r}")
    w = Whisper()
    n = pronto(Runtime(laco), w)
    falas, _ = ouvir(n, VOZ)
    checa(n.contas["reservas"] == 1, "a repetição vai pelo caminho do laço", str(falas))
    try:
        nano.RESERVA_NAS_JANELAS = False
        n = pronto(Runtime(laco), Whisper())
        falas, _ = ouvir(n, VOZ)
        checa(falas is None and n.contas["reservas"] == 0, "no padrão, a repetição sai marcada", str(falas))
        n = pronto(Runtime(RuntimeError("quebrou")), Whisper())
        falas, _ = ouvir(n, VOZ)
        checa(falas == [(0.0, "o whisper ouviu")], "no padrão, erro do Nano ainda vai ao Whisper", str(falas))
        n = pronto(Runtime(RuntimeError("quebrou")), abrir=OSError("sem memória"))
        try:
            falas, _ = ouvir(n, VOZ)
            checa(False, "Nano em erro e Whisper sem abrir: a falha sobe", str(falas))
        except OSError:
            checa(True, "Nano em erro e Whisper sem abrir: a falha sobe")
    finally:
        nano.RESERVA_NAS_JANELAS = True


def ao_vivo() -> None:
    n = pronto(Runtime("ao vivo"), Whisper())
    tr = reco.OVTranscriber()
    tr._pipeline = lambda progresso: n
    tr._key = (nano.MODELO, "CPU")
    live, textos = reco.LiveTranscriber(tr), []
    live._on_text = lambda quem, texto: textos.append(texto)
    audio = seno(5)
    live._total_amostras["mic"] = audio.size
    with Silero([(0, 5)]):
        live._transcrever_grupo("mic", audio, [(0, audio.size)])
    checa(textos == ["ao vivo"] and live._contexto["mic"] == "ao vivo", "ao vivo pelo Nano", str(textos))


def duas_formas() -> None:
    """A mesma janela com e sem o Whisper; a forma «marca» tem de sair igual da derivada do registro."""
    voz_longa, voz_curta = [(0, 2)], [(0, 0.5)]                 # ~62 e ~16 quadros firmes: fala e um «sim»
    casos = [("vazio com fala", "", voz_longa), ("vazio com um «sim»", "", voz_curta),
             ("laço com voz curta", LACO, voz_curta),
             ("vazio sem Silero", "", None), ("vazio em ruído", "", RUIDO)]
    esperado_marca = [True, False, True, True, False]
    try:
        for (nome, texto, voz), marca in zip(casos, esperado_marca, strict=True):
            notas = []
            nano.RESERVA_NAS_JANELAS = True
            com = pronto(Runtime(texto), Whisper())
            com.anotar = notas.append
            ouvir(com, voz)
            nano.RESERVA_NAS_JANELAS = False
            sem = pronto(Runtime(texto), Whisper())
            falas, ctx = ouvir(sem, voz)
            derivada = bool(notas[0].get("marca"))
            checa((falas is None) == marca == derivada and sem.contas["reservas"] == 0 and (marca or falas == []),
                  f"sem reserva, {nome}: {'marca' if marca else 'nada'}, sem carregar o Whisper", f"{falas} {derivada}")
        audio = seno(80)
        audio[int(30 * SR):int(30.3 * SR)] = 0
        n = pronto(Runtime("primeira", "", "terceira"), Whisper())
        falas, _ = ouvir(n, VOZ, audio=audio)
        checa(len(falas) == 3 and falas[1] == (list(nano.partir(audio))[1][0], "[trecho não transcrito]"),
              "pedaço perdido no meio da janela longa ganha marca, não some", str(falas))
    finally:
        nano.RESERVA_NAS_JANELAS = True
    notas = []
    n = pronto(Runtime(""), Whisper("o whisper ouviu"))
    n.anotar = notas.append
    ouvir(n, VOZ)
    checa(n.devolvido == {"texto": 1} and notas[0]["reserva"] == "texto" and notas[0]["motivo"] == "vazio",
          "a reserva é contada pelo que devolveu", str(n.devolvido))
    casos = [(None, None, "marca"), ([], [], "nada"), ([], ["E aí."], "enchimento"),
             ([(0.0, "Þetta er það")], ["x"], "islandês"), ([(0.0, "Obrigado.")], ["x"], "enchimento ou outra escrita")]
    cfg = SimpleNamespace(language="<|pt|>")
    obtido = [nano.classificar(f, c, cfg) for f, c, _ in casos]
    checa(obtido == [e for _, _, e in casos], "classes do que a reserva devolve", str(obtido))


def solta_a_reserva() -> None:
    n = pronto(Runtime(""), Whisper())
    tr = reco.OVTranscriber()
    tr.nano, tr._pipe = n, n
    with nano.em_lote(tr):
        ouvir(n, VOZ)
        checa(n._reserva is not None, "a reserva fica carregada durante o lote")
    checa(n._reserva is None, "e sai da memória ao fim dele")
    ouvir(n, VOZ)
    nano.soltar(tr)
    checa(n._reserva is None and n.contas["reservas"] == 2, "fim do ao vivo também solta; o próximo uso recarrega")
    tr._pipe = n.reserva()                      # o Nano não abriu: o Whisper é o pipeline principal
    nano.soltar(tr)
    checa(n._reserva is not None, "quando é o pipeline principal, o Whisper fica")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
    from reco_engine.core import Core
    soltos = []
    motor = SimpleNamespace(_tr=tr, transcribing=True)
    fora = SimpleNamespace(nano=SimpleNamespace(soltar=soltos.append))
    Core.soltar_reserva(motor, fora)
    checa(soltos == [], "no motor, com um lote em curso a reserva fica")
    motor.transcribing = False
    Core.soltar_reserva(motor, fora)
    checa(soltos == [tr], "sem lote, o fim da gravação solta")


if __name__ == "__main__":
    reco.LANG = "pt"
    checa(nano.RESERVA_NAS_JANELAS is False, "padrão: um modelo só; o trecho não entendido sai marcado")
    nano.RESERVA_NAS_JANELAS = True             # as provas abaixo cobrem a forma com o Whisper de reserva
    for prova in (janelas, longa, no_canal, download_e_troca, download_conferido, escolha_e_audio, baixo_uso, repeticao,
                  ao_vivo, duas_formas, solta_a_reserva):
        prova()
    print(f"cohere nano: falhas {len(FALHAS)}")
    sys.exit(1 if FALHAS else 0)
