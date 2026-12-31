"""Leitura de um canal de captura do `DualRecorder`: buffer de 1 s e dreno da cauda (#17).

Fora do `reco.py` porque ele não cresce (trava `tools/tamanho.json`); o `reco.py` importa
`CAP_BUFFER_S` e `ler_canal` e cada thread de captura (`_rec_mic`, `_rec_sys`) chama
`ler_canal` dentro do `with rec as r:`.

A1. O `blocksize` do `soundcard` vira a DURAÇÃO do buffer que o WASAPI aloca
(`mediafoundation.py`, `bufferduration = blocksize / samplerate`). Com `blocksize=CHUNK`
(1024) eram 22 ms: o thread que demorasse mais que isso para voltar ao `record()` (GIL,
scheduler, GC) via o WASAPI sobrescrever amostras não lidas, e o `_pump`, que pareia por
contagem, gravava a perda como defasagem permanente entre mic e sistema. Com 1 s, uma
parada de até ~1 s não perde nada. A leitura continua em blocos de `CHUNK`: o
`soundcard` junta pacotes até completar o pedido e guarda a sobra, então o VU, o modo ao
vivo e a latência não mudam.

A1b. O laço sai no `_stop_ev`, e o `__exit__` do recorder descarta o que ficou no buffer do
WASAPI. Com 22 ms isso era pouco; com 1 s, um thread atrasado na hora do Parar perderia até
1 s do fim. `drenar_cauda` lê, antes do `__exit__`, os pacotes que já existem (laço
condicionado a `GetNextPacketSize > 0`, com teto de tempo e de quadros, porque o stream
segue rodando) e devolve a sobra do `record()`. Não usa `record(numframes=None)` com o
buffer vazio: ali o `soundcard` espera ~40 ms e fabrica zeros pelo relógio (legado-020).

A3. GIL (25/11/2026, sem som). Com outro thread Python disputando a GIL no mesmo processo, cada
retomada de um thread depois de uma chamada externa (cffi do WASAPI, numpy, libmp3lame) espera até
o intervalo de troca (5 ms); o leitor, o `_pump` e o codificador fazem dezenas por pacote e deixam
de acompanhar o tempo real. Medido com o `DualRecorder` inteiro sobre um WASAPI falso em tempo real e
um thread em trabalho puro (30 s): com 5, 2 e 1 ms o gravador perdeu a gravação (`NoAudioCaptured`) ou
saiu com ~21 s dos 30, com 6 a 13 s de zeros no mic, 11 a 28 s no sistema e `stop()` de 3 a 27 s; com
0,5 e com 0,25 ms (1 ou 3 threads de carga) saiu 30,0 s, zeros ≤ 0,02 s e `stop()` em 70 a 350 ms.
`gil_curto()` baixa o intervalo para `GIL_TROCA_S` quando o primeiro leitor começa (não se o Parar já
veio) e `gil_normal()` o devolve quando o arquivo fecha (`close`/`discard`).
Prova e varredura: `tools/test_captura_gil.py [--extras]`.

Roadmap: `roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md` (Fase A) e
`roadmap/2026-11-16-issues-17-21-22-34.md` (passo 3). Prova: `tools/test_captura.py` (sem
hardware, WASAPI falso). Em hardware (`tools/test_gravacao_sob_carga.py`) a prova ficou
incompleta e com o critério da carga parada reprovado: ver o passo 3 daquele roadmap.
"""
import sys
import threading
import time

import numpy as np

GIL_TROCA_S = 0.00025       # A3: intervalo de troca da GIL durante a sessão (padrão do Python: 5 ms)
CAP_BUFFER_S = 1.0         # A1: buffer de captura pedido ao WASAPI (s); 0,25 s ainda perdia
                            # 120-270 ms nos eventos medidos de 21/08 (roadmap do salto § 1.1)
DRENO_TETO_S = 0.25         # A1b: teto de tempo do dreno; o stop() inteiro tem de ficar < 500 ms
DRENO_TETO_BUFFERS = 2      # A1b: teto de quadros do dreno, em buffers inteiros
SILENCIO_S = 2.0            # A2: sem pacote por mais que isso, completa com zeros até o relógio
                            # (sob carga houve esperas de 1,6 s com o áudio chegando depois)
FOLGA_S = 0.2               # A2: nunca completa os últimos 200 ms (um pacote atrasado ainda vem)
TOLERANCIA_S = 0.02         # A2: diferença menor que isso entre posição e contagem não se corrige


_gil = {"antes": None}
_gil_lk = threading.Lock()


def gil_curto():
    """A3: baixa o intervalo de troca da GIL para `GIL_TROCA_S`. Idempotente: guarda o valor de
    antes só na primeira chamada."""
    with _gil_lk:
        if _gil["antes"] is None:
            _gil["antes"] = sys.getswitchinterval()
            sys.setswitchinterval(GIL_TROCA_S)


def gil_normal():
    """A3: devolve o intervalo de antes. Idempotente: sem `gil_curto()` antes, não faz nada."""
    with _gil_lk:
        if _gil["antes"] is not None:
            sys.setswitchinterval(_gil["antes"])
            _gil["antes"] = None


class TravaEscrita:
    """Base do `MP3Writer`: `feed`, `close` e `discard` sob a mesma trava (#17, 17/11).

    O `stop()` espera o thread do codificador por 3 s e fecha o arquivo; sob carga o
    codificador ainda está no meio de um `feed` (a cauda acumulada pelo buffer de 1 s do
    A1) e os dois threads entram juntos no libmp3lame: assert em `bitstream.c` (o
    processo morre, rc 3), falha de memória (rc 139) ou arquivo truncado. Com a trava, o
    `close` espera o `feed` em curso e todo `feed` depois do fechamento é descartado.
    Prova sem som: `tools/test_captura.py` (fechar com o `feed` no meio)."""

    def _trava(self):
        return self.__dict__.setdefault("_lk_escrita", threading.Lock())   # setdefault: atômico

    def feed(self, *a, **k):
        with self._trava():
            if self._cont is not None:
                self._feed(*a, **k)

    def aquecido(self, ms=20):
        """Passa `ms` de silêncio pelo reamostrador e pelo codificador deste escritor ANTES de o gravador ter
        threads de captura, e devolve o próprio escritor. O 1º `feed` inicializa os dois com a GIL presa: medido em
        26/11 com a CPU cheia, ~1,3 s duas vezes (o pedaço de ~10 s do alinhamento chega junto), a captura parou
        ~3 s, deu zeros e avisos no WASAPI. Aqui ninguém está capturando ainda. `samples` não conta (o «nada
        capturado» continua certo) e o silêncio fica no começo do arquivo, igual nos dois canais. Falhou: segue sem
        aquecer, como antes."""
        try:
            with self._trava():
                if self._cont is not None:
                    z = np.zeros(max(1, int(self._in_sr * ms / 1000)), np.float32)
                    try:
                        self._feed(z, z)
                    finally:
                        self.samples = 0                # mesmo se o `_feed` falhou no meio: «nada capturado» segue certo
        except Exception as e:
            print(f"[encode] aquecimento do escritor falhou, segue sem aquecer: {e}")
        return self

    def close(self):
        try:
            with self._trava():
                return self._close()
        finally:
            gil_normal()                                # o arquivo fechou: a sessão acabou (A3)

    def discard(self):
        try:
            with self._trava():
                return self._discard()
        finally:
            gil_normal()


def _pacote(r):
    """Um pacote do WASAPI com o horário dele (QPC, em ns), ou None se o WASAPI marcou erro
    de horário. O `soundcard` chama o mesmo `GetBuffer`, mas passa NULL nas duas posições e
    perde a informação que diz se um trecho foi atraso ou silêncio de verdade."""
    import soundcard.mediafoundation as mf
    ffi = mf._ffi
    data, n, fl = ffi.new("BYTE**"), ffi.new("UINT32*"), ffi.new("DWORD*")
    dev, qpc = ffi.new("UINT64*"), ffi.new("UINT64*")
    cli = r._ppCaptureClient
    mf._com.check_error(cli[0][0].lpVtbl.GetBuffer(cli[0], data, n, fl, dev, qpc))
    nch, nf, flags = len(set(r.channelmap)), n[0], fl[0]
    if nf and data[0] == ffi.NULL:
        raise RuntimeError("Could not create capture buffer")
    chunk = (np.frombuffer(ffi.buffer(data[0], nf * 4 * nch), dtype=np.float32).copy() if nf
             else np.zeros(0, np.float32))
    if flags & 0x2:                                     # AUDCLNT_BUFFERFLAGS_SILENT
        chunk[:] = 0
    if r._is_first_frame:                               # o 1º pacote sempre vem marcado
        flags &= ~0x1
        r._is_first_frame = False
    r._descontinuo = bool(flags & 0x1)                  # o `Relogio` anota hora e salto (diagnostico)
    if flags & 0x1:                                     # DATA_DISCONTINUITY: o mesmo aviso do soundcard
        import warnings
        warnings.warn("data discontinuity in recording", mf.SoundcardRuntimeWarning, stacklevel=2)
    if nf:
        r._capture_release(nf)
    return chunk, (None if flags & 0x4 else qpc[0] * 100)   # 0x4: TIMESTAMP_ERROR


class Relogio:
    """A2 (#17, 17/11): substitui o `_record_chunk` do `soundcard` num recorder.

    O original, sem pacote por 40 ms, inventa zeros pelo relógio; sob carga o pacote real
    chega depois mesmo assim e o canal fica com mais amostras que o tempo (noite de 17/11:
    48 s no mic e 126 s no sistema, em 180 s). Aqui cada pacote traz o horário do 1º quadro
    (QPC): a contagem do canal acompanha esse horário. Pacote atrasado depois de zeros
    inventados perde a parte que os zeros já cobriram; buraco real (silêncio do loopback,
    pacote perdido) vira zeros do tamanho exato. Zero inventado só depois de `SILENCIO_S`
    sem pacote, e só até `FOLGA_S` antes do relógio. Sem horário (TIMESTAMP_ERROR), o pacote
    entra como veio. Prova sem som: `tools/test_captura.py` § A2."""

    def __init__(self, r, parar=None, pacote=_pacote, agora=time.perf_counter_ns,
                 dormir=time.sleep):
        self.r, self.parar, self.pacote, self.agora, self.dormir = r, parar, pacote, agora, dormir
        self.sr, self.nch = r.samplerate, len(set(r.channelmap))
        self.t0 = agora()                               # o stream já foi iniciado no __enter__
        self.ocioso = None
        self.emitidos = 0
        self.prox = 0           # posição (quadros desde t0, pelo QPC) que o próximo pacote deveria ter
        self.pend = 0           # zeros inventados desde o último pacote real (ou sobra a cortar)
        # Diagnóstico, em quadros. `buracos`: zeros de buraco real, o salto do horário entre dois
        # pacotes (`_acertar`: silêncio do loopback ou áudio que o WASAPI descartou). `esperas`:
        # zeros inventados porque não veio pacote por `SILENCIO_S` (`_inventar`). `cortados`:
        # áudio real que chegou depois de os zeros já o terem coberto.
        self.buracos = self.esperas = self.cortados = 0
        self.lag_max_ns = 0     # maior idade de um pacote quando o leitor o pegou (QPC): leitor preso
        self.eventos = []       # (segundo, tipo, duração em s) de cada zero acima de 100 ms, até 50
        # Diagnóstico dos avisos de descontinuidade (o `glitches` de `test_gravacao_sob_carga.py` conta o
        # aviso, não zeros): `n_descont` pacotes marcados DATA_DISCONTINUITY e, dos primeiros 50, (segundo,
        # quadros do pacote, salto em ms que o `Relogio` viu nele: >0 buraco, <0 corte, 0 marca sem buraco).
        self.n_descont, self.descont, self.ult_falta = 0, [], 0

    @property
    def inventados(self):
        """Todos os zeros que não vieram do dispositivo (a soma de antes da separação)."""
        return self.buracos + self.esperas

    def _evento(self, quadros, tipo):
        if quadros >= int(0.1 * self.sr) and len(self.eventos) < 50:
            self.eventos.append((round((self.agora() - self.t0) / 1e9, 1), tipo,
                                 round(quadros / self.sr, 2)))

    def _quadros(self, ns):
        return int(round(ns / 1e9 * self.sr))

    def _inventar(self, folga_s):
        """Zeros até `folga_s` antes do relógio; None se a contagem já chegou lá."""
        falta = self._quadros(self.agora() - self.t0) - int(folga_s * self.sr) - self.emitidos
        if falta <= 0:
            return None
        self.emitidos += falta
        self.esperas += falta
        self._evento(falta, "espera")
        self.pend += falta
        return np.zeros(falta * self.nch, np.float32)

    def _acertar(self, chunk, qpc):
        """Compara o pacote só com o anterior (salto = horário dele − onde o anterior acabou),
        nunca com o relógio desde o começo: a deriva lenta entre o relógio da placa e o QPC
        (50 a 100 ppm) não dispara nada. Salto maior que os zeros já inventados = buraco real
        (silêncio, perda): zeros do tamanho que falta. Menor = os zeros cobriram áudio que
        chegou atrasado: corta esse tanto do começo do pacote (e do seguinte, se sobrar)."""
        nf = len(chunk) // self.nch
        self.ult_falta = 0
        if qpc is None:                                 # sem horário: entra como veio
            self.emitidos += nf
            self.pend = 0
            self.prox = None
            return chunk
        self.lag_max_ns = max(self.lag_max_ns, self.agora() - qpc)
        pos = self._quadros(qpc - self.t0)
        if self.prox is None:                           # o anterior veio sem horário: não há com quem
            salto = self.pend                           # comparar, e o inventado não corta áudio real
        else:
            salto = pos - self.prox
            if abs(salto) <= TOLERANCIA_S * self.sr:    # imprecisão do horário: não é buraco
                salto = 0
        falta = salto - self.pend                       # os zeros que inventamos têm conta exata
        self.ult_falta = falta
        self.prox, self.pend = pos + nf, 0
        if falta > 0:
            chunk = np.concatenate([np.zeros(falta * self.nch, np.float32), chunk])
            self.buracos += falta
            self._evento(falta, "buraco")
        elif falta < 0:
            corte = min(-falta, nf)
            chunk = chunk[corte * self.nch:]
            self.cortados += corte
            self.pend = -falta - corte                  # o que não coube neste pacote, corta no próximo
        self.emitidos += len(chunk) // self.nch
        return chunk

    def __call__(self):
        while True:
            if self.r._capture_available_frames() == 0:
                if self.ocioso is None:
                    self.ocioso = self.agora()
                self.dormir(self.r.deviceperiod[1] / 4)
                if self.r._capture_available_frames():      # chegou áudio enquanto dormia (máquina
                    continue                                # carregada): lê, não inventa por cima
                parando = self.parar is not None and self.parar.is_set()
                if parando or (self.agora() - self.ocioso) / 1e9 > SILENCIO_S:
                    zeros = self._inventar(0.0 if parando else FOLGA_S)
                    if zeros is None and parando:           # no Parar o record() não pode esperar
                        self.emitidos += 1
                        self.esperas += 1                   # conta como zero inventado, no diagnóstico
                        self.pend += 1
                        zeros = np.zeros(self.nch, np.float32)
                    if zeros is not None:
                        self.ocioso = self.agora()
                        return zeros
                continue
            self.ocioso = None
            bruto, qpc = self.pacote(self.r)
            chunk = self._acertar(bruto, qpc)
            if getattr(self.r, "_descontinuo", False):
                self._descontinuidade(len(bruto) // self.nch)
            if len(chunk):
                return chunk

    def _descontinuidade(self, quadros):
        """Anota o pacote que veio marcado DATA_DISCONTINUITY (diagnóstico, sem critério)."""
        self.n_descont += 1
        if len(self.descont) < 50:
            self.descont.append((round((self.agora() - self.t0) / 1e9, 1), quadros,
                                 round(self.ult_falta / self.sr * 1000)))


def _mono(data, media):
    """Bloco do `soundcard` (quadros x canais) vira vetor float32 contíguo: o mic usa o
    1º canal, o loopback a média dos canais (igual ao laço antigo do `reco.py`)."""
    if data.ndim > 1:
        data = data.mean(axis=1) if media else data[:, 0]
    return np.ascontiguousarray(data, dtype=np.float32)


def drenar_cauda(r, guarda, sr=48000):
    """A1b: entrega a `guarda` o que já está no buffer do WASAPI e a sobra do `record()`.
    Devolve quantos quadros leu do WASAPI. Nunca levanta: falha no dreno não pode virar
    erro de canal na hora do Parar."""
    lidos, teto = 0, int(DRENO_TETO_BUFFERS * CAP_BUFFER_S * sr)
    fim = time.perf_counter() + DRENO_TETO_S
    try:
        disponivel = getattr(r, "_capture_available_frames", None)
        while (disponivel is not None and lidos < teto and time.perf_counter() < fim
               and disponivel() > 0):
            data = r.record(numframes=None)     # sobra pendente + 1 pacote, sem esperar
            lidos += len(data)
            guarda(data)
        resto = r.flush()
        if len(resto):
            guarda(resto)
    except Exception:
        pass
    return lidos


def priorizar_captura():
    """O thread que lê o microfone passa na frente dos outros (THREAD_PRIORITY_HIGHEST). Com o processo abaixo
    do normal (transcrição em lote com o Cohere Nano, `nano.em_lote`), ele continua como um thread normal."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        k.SetThreadPriority(k.GetCurrentThread(), 2)
    except (AttributeError, OSError):
        pass


def ler_canal(r, numframes, parar, pausa, chunks, lock, nivel, media=False, sr=48000):
    """Laço de um thread de captura: lê blocos de `numframes` até `parar`, guarda em
    `chunks` (sob `lock`) e chama `nivel(rms)`; em pausa lê e descarta (o buffer não
    estoura e os dois canais cortam juntos). Ao parar, drena a cauda (A1b)."""
    def guarda(data):
        if pausa.is_set():
            return                              # keep draining, keep nothing
        arr = _mono(data, media)
        with lock:
            chunks.append(arr)
        if arr.size:
            nivel(float(np.sqrt(np.mean(arr ** 2))))

    priorizar_captura()
    if not parar.is_set():      # A3: devolvido no close/discard do arquivo; leitor que abre o dispositivo
        gil_curto()             # depois do Parar (dispositivo lento) sairia do laço sem ninguém para devolver
    if hasattr(r, "deviceperiod") and hasattr(r, "_capture_available_frames"):
        r._record_chunk = Relogio(r, parar)             # A2: contagem presa ao horário do pacote
    while not parar.is_set():
        guarda(r.record(numframes=numframes))
    return drenar_cauda(r, guarda, sr)
