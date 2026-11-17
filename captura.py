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

Roadmap: `roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md` (Fase A) e
`roadmap/2026-11-16-issues-17-21-22-34.md` (passo 3). Prova: `tools/test_captura.py` (sem
hardware, WASAPI falso). Em hardware (`tools/test_gravacao_sob_carga.py`) a prova ficou
incompleta e com o critério da carga parada reprovado: ver o passo 3 daquele roadmap.
"""
import threading
import time

import numpy as np

CAP_BUFFER_S = 1.0          # A1: buffer de captura pedido ao WASAPI (s); 0,25 s ainda perdia
                            # 120-270 ms nos eventos medidos de 21/08 (roadmap do salto § 1.1)
DRENO_TETO_S = 0.25         # A1b: teto de tempo do dreno; o stop() inteiro tem de ficar < 500 ms
DRENO_TETO_BUFFERS = 2      # A1b: teto de quadros do dreno, em buffers inteiros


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

    def close(self):
        with self._trava():
            return self._close()

    def discard(self):
        with self._trava():
            return self._discard()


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

    while not parar.is_set():
        guarda(r.record(numframes=numframes))
    return drenar_cauda(r, guarda, sr)
