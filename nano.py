"""Cohere Transcribe 2.0 Nano no lugar do Whisper, com o Whisper turbo de reserva (0.3.5).

Fora do `reco.py` porque ele não cresce (trava `tools/tamanho.json`).

O Nano recebe a **mesma janela** que o Whisper receberia (`vad.ouvir`, no microfone já sem eco): janelas,
horários e separação de quem fala não mudam. O trecho que ele não entende (vazio com voz firme, erro ou laço) segue
uma das duas formas, escolhida em `RESERVA_NAS_JANELAS`: o Whisper turbo ouve só aquele trecho (carregado nessa
hora, solto no fim da gravação) ou o trecho sai marcado como não transcrito. Nas duas, o Whisper ouve tudo quando
o Nano não abre.

O modelo é a exportação ONNX int8 do Nano (istupakov, sobre o CohereLabs/cohere-transcribe-2.0-nano, Apache 2.0),
com revisão fixada e conferida por SHA256: só dados, nenhum código. Baixa na primeira vez (~490 MB); não vai no
instalador. O preparo do áudio e a decodificação repetem os do `onnx-asr` 0.14.0 (MIT), que foi o usado na escuta
às cegas; `tools/comparar_nano.py` compara o texto dos dois. Créditos em `assets/nano/CREDITOS.md`.

Prova sem modelo: `python tools/test_nano.py`.
"""
import contextlib
import hashlib
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import vad
from antiloop import na_escrita

MODELO = "cohere-nano"                  # o "tamanho" que o `set_model` recebe
RESERVA = "large-v3-turbo"
REPO = "istupakov/cohere-transcribe-2.0-nano-onnx"
REVISAO = "973ca64d832712b3f731cf6c3aa6e36235400fe4"
PASTA = "cohere-transcribe-2-nano-int8"
ARQUIVOS = {                            # nome: (bytes, sha256)
    "encoder-model.int8.onnx": (395566171, "6dbf416a67c1fd426b4b14af46351da7ab04d6068db56160cd56c5e515dd9534"),
    "decoder-model.int8.onnx": (93081543, "294c0e8cbedd6e4a1dca5b35fb9a01e76ece91e398ca434f2ac2cbeef1a88598"),
    "vocab.txt": (207432, "21ab6cd6f8e45f78021764f2e904e66434ff3a82508463a7f0a218eada320899"),
}
LINGUAS = {"pt": 149, "en": 62, "pl": 148}
SR, TETO_S, PISO_S = 16000, 35, 20      # acima de 35 s o modelo pula fala
MINIMO = SR // 10                       # menos de 100 ms: nada a ouvir
MAX_TOKENS = 512
CAMADAS_E_LADOS, KV = 8, 512            # cache do decodificador: 4 camadas × (própria, cruzada)
ESPERA_NOVA_TENTATIVA_S = 300           # sem internet, o ao vivo não tenta baixar a cada janela
NUCLEOS_BAIXO_USO = 4                   # «Modo de baixo uso»: o Nano roda no processador (o Whisper, na placa)
ABAIXO_DO_NORMAL = 0x4000               # classe de prioridade do Windows
RESERVA_NAS_JANELAS = True              # False: o trecho que o Nano não entende sai marcado, sem Whisper
MARCA_MIN_FIRMES = 29                   # quadros de voz firme (~0,9 s) para o vazio virar marca: fala real tem
                                        # 29 ou mais (medida de 29/12, `vad.MIN_FIRMES`); um «sim» solto, menos


def _prioridade(classe: int | None = None) -> int:
    """Lê a classe de prioridade do processo e, se pedida, troca. 0 fora do Windows."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.GetPriorityClass.argtypes = [ctypes.c_void_p]
        k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        eu = k.GetCurrentProcess()
        antes = k.GetPriorityClass(eu)
        if classe:
            k.SetPriorityClass(eu, classe)
        return antes
    except (AttributeError, OSError):
        return 0


def soltar(tr) -> None:
    """Fim da gravação ou do lote: o Whisper de reserva sai da memória. Quando ele é o pipeline principal (o Nano
    não abriu), fica."""
    n = getattr(tr, "nano", None)
    if n is not None and tr._pipe is n:
        n.soltar_reserva()


@contextlib.contextmanager
def em_lote(tr):
    """Transcrição em lote com o «Modo de baixo uso» marcado (Nano ou Whisper): prioridade abaixo do normal,
    devolvida ao fim. Os threads de captura sobem a própria prioridade (`captura.ler_canal`), então gravar
    durante a transcrição não muda. Ao fim, com ou sem o baixo uso, a reserva é solta."""
    antes = _prioridade(ABAIXO_DO_NORMAL) if getattr(tr, "baixo_uso", False) else 0
    try:
        yield
    finally:
        if antes:
            _prioridade(antes)
        soltar(tr)


def escolhido(cfg: dict) -> str:
    """O que vai ao `set_model`: o Nano, se o usuário o escolheu, senão o tamanho do Whisper."""
    return MODELO if cfg.get("transcritor") == "nano" else cfg.get("model") or RESERVA


def aplicar(tr, cfg: dict) -> None:
    """Leva a escolha da tela ao transcritor; vale na transcrição seguinte."""
    tr.baixo_uso = bool(cfg.get("baixo_uso"))
    tr.set_model(escolhido(cfg))


# ── Modelo no disco ───────────────────────────────────────────────────────────
def presente(pasta: Path) -> bool:
    return all((pasta / n).is_file() and (pasta / n).stat().st_size == t for n, (t, _) in ARQUIVOS.items())


def _sha256(arq: Path) -> str:
    h = hashlib.sha256()
    with arq.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def baixar(pasta: Path) -> None:
    """Baixa a revisão fixada para `<pasta>.baixando` (retoma o que já veio), confere e só então renomeia."""
    from huggingface_hub import snapshot_download
    tmp = pasta.with_name(pasta.name + ".baixando")
    snapshot_download(REPO, revision=REVISAO, local_dir=str(tmp), allow_patterns=[*ARQUIVOS, "LICENSE"])
    for nome, (tamanho, sha) in ARQUIVOS.items():
        arq = tmp / nome
        if not arq.is_file() or arq.stat().st_size != tamanho or _sha256(arq) != sha:
            arq.unlink(missing_ok=True)             # a próxima tentativa baixa só este
            raise RuntimeError(f"{nome} chegou diferente do esperado")
    if pasta.exists():                              # sobra incompleta
        import shutil
        shutil.rmtree(pasta)
    tmp.rename(pasta)


# ── Áudio → características (NemoPreprocessorNumpy do onnx-asr, um áudio por vez) ───
def _arquivo_mel() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets" / "nano" / "mel128.npz"


def caracteristicas(audio: "np.ndarray") -> tuple:
    """(1, 128, quadros) normalizado por banda e o número de quadros válidos."""
    with np.load(_arquivo_mel()) as dados:
        banco = dados["nemo128"]
    x = np.asarray(audio, np.float32)[None, :].copy()
    x = x - 0.97 * np.pad(x, ((0, 0), (1, 0)))[:, :-1]
    x = np.pad(x, ((0, 0), (256, 256)))
    quadros = np.lib.stride_tricks.sliding_window_view(x, 512, axis=1)[:, ::160]
    quadros = quadros * np.pad(np.hanning(400), (56, 56))
    energia = np.abs(np.fft.rfft(quadros, 512)).astype(np.float32) ** 2
    log_mel = np.log(np.matmul(energia, banco) + float(2 ** -24))
    n = np.array([len(audio) // 160], np.int64)
    valido = np.arange(log_mel.shape[1])[None, :, None] < n[:, None, None]
    media = np.divide(np.where(valido, log_mel, 0.0).sum(axis=1, keepdims=True), n[:, None, None], dtype=np.float32)
    var = np.divide(np.where(valido, (log_mel - media) ** 2, 0.0).sum(axis=1, keepdims=True),
                    n[:, None, None] - 1, dtype=np.float32)
    saida = np.where(valido, (log_mel - media) / (np.sqrt(var) + 1e-5), 0.0)
    return saida.transpose(0, 2, 1).astype(np.float32), n


# ── Vocabulário e decodificação gulosa ────────────────────────────────────────
class Vocabulario:
    def __init__(self, pasta: Path):
        linhas = (pasta / "vocab.txt").read_text(encoding="utf-8").split("\n")
        pares = [ln.split(" ") for ln in linhas if ln]
        self.textos = {int(i): tok.replace("\u2581", " ") for tok, i in pares}
        self.ids = {tok: i for i, tok in self.textos.items()}
        self.fim = self.ids["<|endoftext|>"]

    def prompt(self, lingua: str) -> list:
        marcas = ("<|startofcontext|>", "<|startoftranscript|>", "<|pnc|>", "<|verbatim|>")
        return [self.ids[" "], *(self.ids[m] for m in marcas), LINGUAS.get(lingua, LINGUAS["en"])]

    def texto(self, ids: list) -> str:
        pedacos = []
        for i in ids:
            p = self.textos.get(i)
            if p is None or p.startswith("<|") or p in ("<unk>", "<pad>"):
                continue
            pedacos.append(bytes.fromhex(p[3:5]) if p.startswith("<0x") and len(p) == 6 else p.encode())
        return b"".join(pedacos).decode("utf-8", errors="replace").strip()


def decodificar(runtime, vocab: Vocabulario, audio: "np.ndarray", lingua: str, cancelar=None) -> str:
    """O texto do Nano para um áudio a 16 kHz de até 35 s."""
    if audio.size < MINIMO:
        return ""
    emb, mascara = runtime.codificar(*caracteristicas(audio))
    prompt = vocab.prompt(lingua)
    ids = np.array([prompt], np.int64)
    memoria = np.zeros((CAMADAS_E_LADOS, 1, 0, KV), np.float32)
    saida = []
    for _ in range(MAX_TOKENS - len(prompt)):
        if cancelar is not None and cancelar.is_set():
            break
        logits, memoria = runtime.passo(ids, emb, mascara, memoria)
        prox = int(logits[0, -1].argmax())
        if prox == vocab.fim:
            break
        saida.append(prox)
        ids = np.array([[prox]], np.int64)
    return vocab.texto(saida)


# ── Runtime (o único pedaço que sabe de OpenVINO) ─────────────────────────────
class RuntimeOpenVINO:
    """Os dois grafos ONNX int8 no OpenVINO, na CPU. Trocar de runtime é trocar esta classe."""

    APARELHO = "CPU"                    # a medição testa "GPU"; o app fica na CPU

    def __init__(self, pasta: Path, cache: Path, nucleos: int = 0):
        """`nucleos` 0 = sem limite (o padrão do OpenVINO)."""
        import openvino as ov
        core = ov.Core()
        conf = {"INFERENCE_PRECISION_HINT": "f32", "CACHE_DIR": str(cache)}
        if nucleos:
            conf["INFERENCE_NUM_THREADS"] = nucleos
        enc = core.read_model(str(pasta / "encoder-model.int8.onnx"))
        # os alinhamentos (horário por palavra) não são usados: fora do grafo, para não serem calculados
        saidas = [enc.output("encoder_embeddings"), enc.output("encoder_mask")]
        enc = ov.Model(saidas, enc.get_parameters(), "encoder")
        self._enc = core.compile_model(enc, self.APARELHO, conf).create_infer_request()
        self._dec = core.compile_model(str(pasta / "decoder-model.int8.onnx"), self.APARELHO, conf).create_infer_request()

    def codificar(self, feats: "np.ndarray", n: "np.ndarray") -> tuple:
        r = self._enc.infer({"audio_signal": feats, "length": n})
        return np.array(r[0]), np.array(r[1])

    def passo(self, ids, emb, mascara, memoria) -> tuple:
        r = self._dec.infer({"input_ids": ids, "encoder_embeddings": emb, "encoder_mask": mascara,
                             "decoder_mems": memoria})
        return np.array(r[0]), np.array(r[1])


class RuntimeOnnx:
    """Os mesmos grafos no `onnxruntime`, que é o que o `onnx-asr` usa. Só entra se o texto do OpenVINO diferir
    do dele (`tools/comparar_nano.py`); aí `RUNTIME` aponta para cá e o `.spec` deixa de excluir o pacote."""

    def __init__(self, pasta: Path, cache: Path, nucleos: int = 0):
        import onnxruntime
        opcoes = onnxruntime.SessionOptions()
        if nucleos:
            opcoes.intra_op_num_threads = nucleos
        self._enc, self._dec = (
            onnxruntime.InferenceSession(str(pasta / f"{n}-model.int8.onnx"), opcoes, providers=["CPUExecutionProvider"])
            for n in ("encoder", "decoder"))

    def codificar(self, feats: "np.ndarray", n: "np.ndarray") -> tuple:
        return tuple(self._enc.run(["encoder_embeddings", "encoder_mask"], {"audio_signal": feats, "length": n}))

    def passo(self, ids, emb, mascara, memoria) -> tuple:
        return tuple(self._dec.run(None, {"input_ids": ids, "encoder_embeddings": emb, "encoder_mask": mascara,
                                          "decoder_mems": memoria})[:2])


RUNTIME = RuntimeOpenVINO


# ── O que fazer com o trecho que o Nano não entendeu ──────────────────────────
def vira_marca(motivo: str, p) -> bool:
    """Sem Whisper: o trecho sai marcado? Laço com voz, sim; vazio ou erro, só com voz bastante. Sem Silero,
    sim (não dá para saber). Quem chama já descartou o que não tem voz nenhuma."""
    if p is None:
        return True
    return motivo == "laco" or vad.firmes(p) >= MARCA_MIN_FIRMES


def classificar(falas: list | None, contexto: list | None, cfg) -> str:
    """O que a reserva devolveu, para a conta (o texto não vai ao log)."""
    if falas is None:
        return "marca"
    texto = " ".join(t for _, t in falas)
    if not texto:
        return "enchimento" if contexto else "nada"
    if any(c in texto for c in "þðÞÐ"):
        return "islandês"
    return "enchimento ou outra escrita" if vad._vazio(texto, cfg) else "texto"


def partir(audio: "np.ndarray"):
    """(início em s, pedaço): acima de 35 s, corta no décimo de segundo mais quieto entre 20 e 35 s."""
    ini = 0
    while audio.size - ini > TETO_S * SR:
        passo = SR // 10
        cortes = range(PISO_S * SR, TETO_S * SR - passo, passo)
        c = min(cortes, key=lambda i: float(np.mean(audio[ini + i:ini + i + passo] ** 2))) + passo // 2
        yield ini / SR, audio[ini:ini + c]
        ini += c
    yield ini / SR, audio[ini:]


def abrir(tr, device: str, progresso, dados: Path, tf):
    """O pipeline do `OVTranscriber` quando o modelo é o Nano. Indisponível (sem internet na 1ª vez, falha ao
    carregar): devolve o próprio Whisper turbo, com o contexto de sempre, e tenta o Nano de novo depois."""
    nucleos = NUCLEOS_BAIXO_USO if getattr(tr, "baixo_uso", False) else 0
    if tr.nano is None or (tr.nano.device, tr.nano.nucleos) != (device, nucleos):
        novo = Nano(dados / "models" / PASTA, dados / "ovcache",
                    lambda: tr._abrir_whisper(RESERVA, device, novo.progresso), nucleos=nucleos)
        tr.nano, novo.device = novo, device
    tr.nano.progresso = progresso          # quem avisar se a reserva precisar baixar ou compilar
    if tr.nano.preparar(progresso, tf):
        tr._pipe, tr._key = tr.nano, (MODELO, device)
    else:
        tr._pipe, tr._key = tr.nano.reserva(), (RESERVA, device)
    return tr._pipe


def _motivo(tr, texto: str | None, lingua: str) -> str | None:
    """Por que o texto do Nano não serve: "erro", "laco", "vazio" (ou só outra escrita); None = serve."""
    if texto is None:
        return "erro"
    if tr._degenerado(texto):
        return "laco"
    return None if na_escrita(texto, lingua).strip() else "vazio"


# ── O transcritor que o `reco.py` usa ─────────────────────────────────────────
class Nano:
    """Faz o papel do pipeline: o `vad.ouvir` entrega cada janela a `ouvir`."""

    def __init__(self, pasta: Path, cache: Path, abrir_reserva, runtime=None, nucleos: int = 0):
        """`abrir_reserva()` → o WhisperPipeline do turbo (chamado só quando uma janela precisa)."""
        self.pasta, self.cache, self.nucleos = pasta, cache, nucleos
        self._abrir_runtime, self._abrir_reserva = runtime or RUNTIME, abrir_reserva
        self._runtime = self._vocab = self._reserva = None
        self._falhou_em = None
        self._trava, self._trava_reserva, self._trava_infer = threading.Lock(), threading.Lock(), threading.Lock()
        self.progresso = None
        self.usos_da_reserva = 0
        self.devolvido = Counter()              # o que a reserva devolveu, por `classificar`
        self.anotar = None                      # medição: recebe um dict por trecho

    @property
    def pronto(self) -> bool:
        return self._runtime is not None

    def preparar(self, progresso, tf) -> bool:
        """Baixa (se falta) e carrega o Nano. False = indisponível agora; a reserva ouve tudo.
        Sem `progresso` (o ao vivo) não baixa: seriam 490 MB calados, com a transcrição seguinte esperando."""
        if progresso is None and self._runtime is None and not presente(self.pasta):
            return False
        with self._trava:
            if self._runtime is not None:
                return True
            if self._falhou_em is not None and time.monotonic() - self._falhou_em < ESPERA_NOVA_TENTATIVA_S \
                    and progresso is None:
                return False
            try:
                if not presente(self.pasta):
                    if progresso:
                        progresso(tf("Baixando o Cohere Nano (primeira vez, {mb} MB)…", mb=490))
                    self.pasta.parent.mkdir(parents=True, exist_ok=True)
                    baixar(self.pasta)
                if progresso:
                    progresso(tf("Preparando o Cohere Nano…"))
                self.cache.mkdir(parents=True, exist_ok=True)
                self._vocab = Vocabulario(self.pasta)
                self._runtime = self._abrir_runtime(self.pasta, self.cache, self.nucleos)
                return True
            except Exception as e:
                print(f"[nano] indisponível: {type(e).__name__}: {e}")
                self._falhou_em = time.monotonic()
                if progresso:
                    progresso(tf("Cohere Nano indisponível — usando o Whisper turbo."))
                return False

    def reserva(self):
        with self._trava_reserva:
            if self._reserva is None:
                self._reserva = self._abrir_reserva()
            return self._reserva

    def soltar_reserva(self) -> None:
        with self._trava_reserva:
            self._reserva = None

    def get_generation_config(self):
        return SimpleNamespace(language="<|pt|>", task="transcribe", return_timestamps=True,
                               initial_prompt="", do_sample=False, temperature=1.0)

    def ouvir(self, tr, cfg, window: "np.ndarray") -> tuple:
        """O mesmo contrato do `vad.ouvir`: (falas, contexto); falas None = avisar trecho não transcrito."""
        falas, contexto, perdidos = [], [], []
        for ini, pedaco in partir(window):
            if tr._cancel.is_set():
                break
            novas, ctx = self._ouvir_pedaco(tr, cfg, pedaco)
            if novas is None:
                perdidos.append(ini)
            falas += [(ini + i, tx) for i, tx in novas or []]
            contexto += ctx or []
        if not perdidos:
            return falas, contexto
        if not falas:                           # a janela toda: quem chamou marca, com os horários dela
            return None, None
        falas += [(i, vad.aviso(cfg)) for i in perdidos]     # só um pedaço: a marca vai no horário dele
        return sorted(falas, key=lambda f: f[0]), contexto

    def _ouvir_pedaco(self, tr, cfg, pedaco: "np.ndarray") -> tuple:
        lingua = str(cfg.language or "").strip("<|>")
        texto = self._ler(tr, pedaco, lingua)
        if tr._cancel.is_set():
            return [], []
        dur = pedaco.size / SR
        nota = {"dur": dur, "bruto": texto, "motivo": _motivo(tr, texto, lingua)}
        if nota["motivo"] is None:
            # o mesmo julgamento do Whisper: enchimento sem voz sai; o contexto fica como veio
            saida = vad._julgar(tr, None, cfg, pedaco, [(0.0, dur, texto)], texto, False), [texto]
        else:
            saida = self._recuperar(tr, cfg, pedaco, nota)
        nota["falas"] = saida[0]
        if self.anotar:
            self.anotar(nota)
        return saida

    def _ler(self, tr, pedaco: "np.ndarray", lingua: str) -> str | None:
        """O texto cru do Nano; None se ele falhou."""
        if self._runtime is None:
            return None
        try:
            with self._trava_infer:             # o ao vivo que passou do tempo ainda pode estar aqui
                return decodificar(self._runtime, self._vocab, pedaco, lingua, tr._cancel)
        except Exception as e:
            print(f"[nano] falhou numa janela: {type(e).__name__}: {e}")
            return None

    def _recuperar(self, tr, cfg, pedaco: "np.ndarray", nota: dict) -> tuple:
        p = vad.probabilidades(pedaco)
        nota["firmes"] = None if p is None else vad.firmes(p)
        if p is not None and not vad.ha_voz(p):
            return [], []                       # ruído: nada a recuperar
        if nota["motivo"] == "vazio" and p is not None and nota["firmes"] < vad.MIN_FIRMES:
            return [], []   # sobra de eco ou estalo: aí o Whisper só inventa (islandês na gravação de 18/08)
        nota["marca"] = vira_marca(nota["motivo"], p)
        if not RESERVA_NAS_JANELAS:
            return (None, None) if nota["marca"] else ([], [])
        falas, contexto = self._pela_reserva(tr, cfg, pedaco)
        nota["reserva"], nota["contexto"] = classificar(falas, contexto, cfg), contexto
        self.devolvido[nota["reserva"]] += 1
        print(f"[nano] reserva ({nota['motivo']}, {nota['firmes']} quadros de voz firme): {nota['reserva']}")
        return falas, contexto

    def _pela_reserva(self, tr, cfg, pedaco: "np.ndarray") -> tuple:
        """A janela no Whisper turbo, sem contexto, pelo caminho de sempre (laço, enchimento)."""
        try:
            pipe = self.reserva()
            do_whisper = pipe.get_generation_config()
            do_whisper.language, do_whisper.task = cfg.language, "transcribe"
            do_whisper.return_timestamps = True
            do_whisper.initial_prompt = ""
            self.usos_da_reserva += 1
            return vad.ouvir(tr, pipe, do_whisper, pedaco)
        except Exception as e:
            print(f"[nano] reserva indisponível: {type(e).__name__}: {e}")
            return None, None
