"""D1: gravacao REAL sob carga. Mede o residual mic x sistema por janela de 5 s, as
descontinuidades do WASAPI por canal e o deficit de amostras do mic (#17).

    python tools/test_gravacao_sob_carga.py [segundos] --fala sintetica --pode-tocar
        [--carga cpu|gil|parada|nenhuma] [--parada-ms 300] [--sem-dreno] [--guardar]
    python tools/test_gravacao_sob_carga.py --autoteste      (sem hardware, sem som)

Grava pelos dispositivos padrao com `reco.DualRecorder` (sem o app), tocando a fala
pelo alto-falante (`fala_para_tocar`/`toca`/`atraso_do_mp3` de
`tools/test_gravacao_alinhada.py`). SOM PELA CAIXA SO COM O "PODE" DO GABRIEL NA
HORA: sem `--pode-tocar` nao toca nem grava nada. `--fala` e `sintetica` (gerada
aqui) ou um arquivo de som sintetico; gravacao dele nunca (recusa Documents/Reco e
nome com "reco"; 16/11/2026: a corrida tocou uma reuniao dele por 1h40). A carga
desliga em `finally`; `stop()` que levanta (NoAudioCaptured) vira linha D1 com
`valida=nao erro=<tipo> GATE=FALHOU`. Morte do LAME (assert em C) mata o processo:
ai nem o `finally` roda, e o roteiro mata a carga que sobrar.

O som toca num processo a parte, aberto ANTES do `start()` do gravador (`toca_processo.Player`: toca zeros
ate o `go`, que vai logo depois do `start()`): nascendo depois, o canal do sistema saia com 0,15 a 1,03 s de
zeros no comeco (25/11).

Cargas: `cpu` = N processos `python -c "while True: pass"` (N = nucleos logicos) mais um preso a cada nucleo
que o Windows deixa parado (hibrido: os de baixo consumo; sem eles a carga nao passava de 85%); `gil` =
um thread Python no mesmo processo em trabalho puro (a disputa de GIL do modo ao vivo);
`parada` = o thread do MIC dorme `--parada-ms` a cada 15 s (pelo callback de nivel, que
roda nele) e 0,1 s antes do Parar: o que o buffer de 22 ms nao aguenta e o de 1 s aguenta
(A1), e a cauda que so o dreno salva (A1b; `--sem-dreno` e o controle negativo).

Linha final `D1 carga=<c> motor=python cpu_medio=<%> pior_ms=<x> seg_acima_50ms=<s>
maior_trecho_acima_50ms_s=<t> glitches=<g> ... GATE=<PASSOU|REPROVOU|INCONCLUSIVO|FALHOU>`
(regra de leitura: roadmap 2026-11-16-issues-17-21-22-34, passo 3). Gate do D1: nenhum
trecho acima de 50 ms por mais de 5 s seguidos; glitches podem ser > 0; menos da metade
das janelas com correlacao confiavel = INCONCLUSIVO. `deficit_mic_ms` = (amostras do
sistema - do mic) / 48: o que o mic perdeu. Nao roda se um MP3 de Documents/Reco mudou
nos ultimos 30 s (o app gravando) e aborta (`valida=nao`) se algum mudar no meio. Apaga
o MP3 no fim (`--guardar` mantem, em temp/). Sem emoji: o console daqui e cp1252.
"""
import argparse
import sys
import threading
import time
import warnings
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))

from carga_cpu import cpu_pct, montar_carga, tempos_cpu  # noqa: E402,F401  (a carga mora la; `import` por quem usa esta ferramenta)

JAN_S = 5.0
LIM_MS = 50.0
PARADA_CADA_S = 15.0


def contar_trechos(janelas, q_min, lim_ms=LIM_MS, jan_s=JAN_S):
    """(segundos acima do limite, maior trecho seguido acima, em s). Janela sem
    correlacao confiavel (q < q_min) nao conta nem interrompe o trecho."""
    acima = corrente = maior = 0
    for _t, d, q in janelas:
        if q >= q_min:
            corrente = corrente + 1 if abs(d) / 16.0 > lim_ms else 0
            acima, maior = acima + (corrente > 0), max(maior, corrente)
    return acima * jan_s, maior * jan_s


def veredito(n_total, n_conf, maior_s, jan_s=JAN_S):
    if n_total == 0 or n_conf * 2 < n_total:
        return "INCONCLUSIVO"
    return "REPROVOU" if maior_s > jan_s else "PASSOU"


def instalar_contador(categoria):
    """Conta os avisos `categoria` por canal, pelo alvo do thread que os emite
    (`_rec_mic`/`_rec_sys`). Um `showwarning` so para o processo, com `always`:
    `catch_warnings` nao isola por thread (legado-019) e o registro de deduplicacao
    engoliria da 2a ocorrencia em diante."""
    cont = {"mic": 0, "sys": 0, "outro": 0}
    original = warnings.showwarning

    def mostra(message, category, filename, lineno, file=None, line=None):
        if issubclass(category, categoria):
            nome = getattr(getattr(threading.current_thread(), "_target", None),
                           "__name__", "")
            cont["mic" if "mic" in nome else "sys" if "sys" in nome else "outro"] += 1
            return
        original(message, category, filename, lineno, file, line)

    warnings.showwarning = mostra
    warnings.simplefilter("always", categoria)
    return cont


def estado_pasta(pastas):
    """nome -> (tamanho, mtime) dos MP3 das pastas do app (so leitura)."""
    return {str(f): (f.stat().st_size, f.stat().st_mtime)
            for p in pastas if Path(p).is_dir() for f in Path(p).glob("*.mp3")}


def autoteste():
    falhas = 0

    def ok(cond, msg):
        nonlocal falhas
        falhas += not cond
        print(("OK    " if cond else "FALHA ") + msg)

    q = 0.15
    j = [(0, 0, .5), (5, 900, .5), (10, 900, .01), (15, 900, .5), (20, 0, .5), (25, 900, .5)]
    ok(contar_trechos(j, q) == (15.0, 10.0), "trecho: janela de q baixo nao quebra nem conta")
    ok(veredito(6, 5, 10.0) == "REPROVOU", "10 s seguidos acima de 50 ms reprova")
    ok(veredito(6, 5, 5.0) == "PASSOU", "uma janela de 5 s acima de 50 ms passa")
    ok(veredito(6, 2, 0.0) == "INCONCLUSIVO", "menos da metade confiavel e inconclusivo")
    ok(contar_trechos([(0, 799, .9)], q) == (0, 0), "49,9 ms nao conta como acima")

    class Aviso(UserWarning):
        pass
    cont = instalar_contador(Aviso)

    def _rec_mic():
        [warnings.warn("x", Aviso, stacklevel=1) for _ in range(3)]

    def _rec_sys():
        warnings.warn("x", Aviso, stacklevel=1)
    for th in (threading.Thread(target=_rec_mic), threading.Thread(target=_rec_sys)):
        th.start(), th.join()
    ok(cont == {"mic": 3, "sys": 1, "outro": 0}, f"contador por canal e sem dedup: {cont}")
    import toca_processo
    import carga_cpu
    falhas += (autoteste_fala() + autoteste_gravar() + autoteste_parada() + carga_cpu.autoteste()
               + toca_processo.autoteste())
    print(f"autoteste: falhas {falhas}")
    return 1 if falhas else 0


def _ok(cond, msg):
    print(("OK    " if cond else "FALHA ") + msg)
    return 0 if cond else 1


def autoteste_fala():
    """A fala nunca sai de gravacao do Gabriel (nada aqui toca som nem le Documents/Reco)."""
    import tempfile
    import wave

    import numpy as np
    import test_gravacao_alinhada as tga

    import reco
    f = 0
    abertos, av_open = [], tga.av.open

    def espiao(p, *a, **k):
        abertos.append(str(p))
        return av_open(p, *a, **k)
    tga.av.open = espiao
    try:
        for fonte in (None, reco.default_output_dir() / "x.flac",
                      Path.home() / "Documents" / "Reco" / "y.opus", "C:/t/gravacao_reco_1.ogg"):
            try:
                tga.fala_para_tocar(10, fonte)
                f += _ok(False, f"fala recusada: {fonte}")
            except ValueError:
                f += _ok(True, f"fala recusada: {fonte}")
        f += _ok(not abertos, f"nenhum arquivo aberto nas recusas: {abertos}")
        f += _ok(barrar(argparse.Namespace(pode_tocar=False, fala="sintetica")) is not None,
                 "sem --pode-tocar nao toca")
        f += _ok(barrar(argparse.Namespace(pode_tocar=True, fala=None)) is not None, "sem --fala nao toca")
        x, _ = tga.fala_para_tocar(20, "sintetica")
        n = 16000 * 10
        y = x[::3][:n + 1600]
        d, q = reco.estimar_offset(y[:n], np.concatenate([np.zeros(800), y])[:n], sr=16000)
        f += _ok(len(x) == 20 * 48000 and abs(abs(d) - 800) <= 2 and q >= reco.ALIGN_Q_MIN,
                 f"fala sintetica: 20 s, atraso de 800 amostras achado ({d:+d}, q={q:.2f})")
        with tempfile.TemporaryDirectory() as tmp:
            curto = Path(tmp) / "curto.wav"
            with wave.open(str(curto), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
                w.writeframes((x[:48000 * 15] * 30000).astype("<i2").tobytes())
            xc, _ = tga.fala_para_tocar(10, curto)
            f += _ok(xc is not None and len(xc) == 480000, "arquivo de 15 s rende 10 s (sem o pulo de 300 s)")
    finally:
        tga.av.open = av_open
    return f


def autoteste_gravar():
    """A carga desliga mesmo quando o stop() levanta (NoAudioCaptured)."""
    import types
    f, desligou = 0, []
    reco_falso = types.SimpleNamespace(default_mic_id=lambda: "m", default_speaker_id=lambda: "s",
                                       OUT_SR=16000, OUT_CH=2, MP3_BR=96)

    ordem = []

    class RecFalso:
        recording = True

        def __init__(self, erro):
            self.erro = erro

        def start(self, *a, **k):
            ordem.append("start")

        def stop(self):
            ordem.append("stop")
            if self.erro:
                raise self.erro("gravacao perdida")
            return Path("x.mp3")

    class PlayerFalso:
        def __init__(self, _x, _parar):
            ordem.append("abre")

        def go(self):
            ordem.append("go")

        def fechar(self):
            ordem.append("fecha")
    a = argparse.Namespace(segundos=0.1, parada_ms=300.0, carga="falsa")
    montar = lambda _c, _p: lambda: desligou.append(1)
    for erro in (RuntimeError, None):
        desligou.clear()
        ordem.clear()
        res = gravar(a, reco_falso, RecFalso(erro), None, PlayerFalso, None, [], {}, montar)
        esperado = "RuntimeError" if erro else None
        f += _ok(desligou == [1] and res[-1] == esperado and (res[0] is None) == bool(erro),
                 f"stop() {'levanta' if erro else 'normal'}: carga desligada {len(desligou)}x, erro={res[-1]}")
        f += _ok(ordem == ["abre", "start", "go", "stop", "fecha"],
                 f"o player abre ANTES do start, o go vem logo depois e o filho fecha no fim: {ordem}")
    import contextlib
    import io
    buf = io.StringIO()
    a.sem_dreno = False
    with contextlib.redirect_stdout(buf):
        rc = laudo(a, None, None, (None, 85.0, 12.0, True, [], "NoAudioCaptured"), None, {},
                   {"mic": 1, "sys": 2})
    linha = buf.getvalue().strip()
    f += _ok(rc == 1 and linha.startswith("D1 ") and "erro=NoAudioCaptured valida=nao GATE=FALHOU" in linha,
             f"gravacao perdida vira linha D1 de falha: {linha}")
    return f


def autoteste_parada():
    """A cauda da ultima parada do mic que cai depois do Parar (adendo 4 do roadmap)."""
    f = 0
    pa = [15.0, 30.0, 45.0, 59.9]
    f += _ok(round(cauda_pos_parar_ms(pa, 300.0, 60.0)) == 200, "parada de 300 ms 0,1 s antes do Parar: 200 ms depois")
    f += _ok(cauda_pos_parar_ms(pa, 300.0, 61.0) == 0.0, "parada que acabou antes do Parar: cauda 0")
    f += _ok(cauda_pos_parar_ms([], 300.0, 60.0) is None and cauda_pos_parar_ms(pa, 300.0, None) is None,
             "sem parada ou sem a hora do Parar: sem cauda (None)")
    return f


def barrar(a):
    """Motivo para nao rodar a corrida (None = roda). Tudo antes de qualquer dispositivo."""
    from test_gravacao_alinhada import fonte_recusada
    if not a.pode_tocar:
        return ("esta corrida TOCA som pela caixa e grava pelo microfone: so com o 'pode' do "
                "Gabriel na hora, e entao --pode-tocar")
    motivo = fonte_recusada(a.fala)
    return f"--fala: {motivo}" if motivo else None


def nivel_com_parada(secs, parada_s, t0_ref, paradas):
    """Callback de nivel que, no thread do mic, dorme `parada_s` nos instantes
    marcados. Fecha sobre `t0_ref[0]` (fixado ao iniciar) e anota cada parada."""
    agenda = [t for t in range(int(PARADA_CADA_S), int(secs - PARADA_CADA_S) + 1,
                               int(PARADA_CADA_S))] + [secs - 0.1]

    def nivel(kind, _v):
        if kind != "mic" or not agenda or t0_ref[0] is None:
            return
        if time.perf_counter() - t0_ref[0] >= agenda[0]:
            agenda.pop(0)
            paradas.append(round(time.perf_counter() - t0_ref[0], 2))
            time.sleep(parada_s)
    return nivel


def instrumentar(reco):
    """Anota o buffer concedido por canal, conta as descontinuidades e devolve uma
    subclasse do `DualRecorder` que conta as amostras de cada canal (nada no reco.py)."""
    import soundcard.mediafoundation as mf
    bufs, enter_orig = {}, mf._Recorder.__enter__

    def enter(self):
        r = enter_orig(self)
        nome = getattr(getattr(threading.current_thread(), "_target", None), "__name__", "")
        bufs["mic" if "mic" in nome else "sys"] = self.buffersize
        return r
    mf._Recorder.__enter__ = enter

    class Contado(reco.DualRecorder):
        n_mic = n_sys = 0

        def _drain_chunks(self):
            m, s = super()._drain_chunks()
            self.n_mic += sum(len(x) for x in m)
            self.n_sys += sum(len(x) for x in s)
            return m, s
    return bufs, instalar_contador(mf.SoundcardRuntimeWarning), Contado


def esperar(segundos, pastas, antes):
    """Espera a corrida; False se um MP3 do app mudar (aborta: tira a carga e o som)."""
    t0, prox = time.perf_counter(), time.perf_counter() + 2.0
    while time.perf_counter() - t0 < segundos:
        time.sleep(0.05)
        if time.perf_counter() >= prox:
            prox += 2.0
            if estado_pasta(pastas) != antes:
                print("um MP3 de Documents/Reco mudou: o app esta gravando; corrida abortada")
                return False
    return True


def gravar(a, reco, rec, x, abrir, out, pastas, antes, montar=None, marcas=None):
    """`abrir(x, parar)` devolve o player (`.go()`, `.fechar()`), aberto e pronto ANTES do `start()` (25/11:
    nascendo depois, o loopback so recebia som 0,15 a 1,03 s depois do inicio); o `go` vai logo apos o `start()`.
    `marcas` (dict, opcional) recebe `parar_s`: o instante do `stop()` em segundos desde o inicio."""
    parar, t0_ref, paradas = threading.Event(), [None], []
    on_level = (nivel_com_parada(a.segundos, a.parada_ms / 1000, t0_ref, paradas)
                if a.carga == "parada" else None)
    desliga = (montar or montar_carga)(a.carga, parar)
    player = None
    try:                                                      # carga e som param mesmo se algo levantar
        player = abrir(x, parar) if abrir else None           # sob a carga: ela ja pesa no spawn do filho
        time.sleep(2.0 if a.carga == "cpu" else 0.0)          # a carga pega antes de gravar
        rec.start(reco.default_mic_id(), reco.default_speaker_id(), on_level=on_level,
                  on_error=lambda k, m: print(f"  [erro {k}] {m}"), out_sr=reco.OUT_SR,
                  out_channels=reco.OUT_CH, bitrate=reco.MP3_BR, out_dir=out)
        if not rec.recording:
            return None
        if player is not None:
            if not player.go():
                print("[toca] o go nao chegou ao filho (morreu ou nao estava pronto): SEM SOM nesta corrida", flush=True)
        c0 = tempos_cpu()
        t0_ref[0] = time.perf_counter()
        valida = esperar(a.segundos, pastas, antes)
        cpu = cpu_pct(c0, tempos_cpu())
        ts = time.perf_counter()
        if marcas is not None:
            marcas["parar_s"] = ts - t0_ref[0]
        try:
            path, erro = rec.stop(), None
        except Exception as e:            # NoAudioCaptured: gravacao inteira perdida (adendo 1)
            path, erro = None, type(e).__name__
        stop_ms = (time.perf_counter() - ts) * 1000
        return path, cpu, stop_ms, valida and estado_pasta(pastas) == antes, paradas, erro
    finally:
        parar.set()
        try:
            if player is not None:
                player.fechar()
        finally:
            desliga()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("segundos", nargs="?", type=float, default=180.0)
    ap.add_argument("--fala", help="'sintetica' ou arquivo de som sintetico (nunca gravacao)")
    ap.add_argument("--pode-tocar", action="store_true",
                    help="o Gabriel disse 'pode' agora para tocar som e gravar pelo microfone")
    ap.add_argument("--carga", choices=["cpu", "gil", "parada", "nenhuma"], default="nenhuma")
    ap.add_argument("--parada-ms", type=float, default=300.0)
    ap.add_argument("--sem-dreno", action="store_true")
    ap.add_argument("--guardar", action="store_true")
    ap.add_argument("--autoteste", action="store_true")
    a = ap.parse_args()
    if a.autoteste:
        return autoteste()
    motivo = barrar(a)
    if motivo:
        print(motivo)
        return 2
    from test_gravacao_alinhada import OUT, atraso_do_mp3, fala_para_tocar
    from toca_processo import Player             # o player num processo a parte, aberto antes do start (25/11/2026)

    import reco
    pastas = [reco.default_output_dir()]
    antes = estado_pasta(pastas)
    if any(time.time() - mt < 30 for _, mt in antes.values()):
        print("um MP3 de Documents/Reco mudou nos ultimos 30 s: o app esta gravando; nao meco")
        return 2
    if a.sem_dreno:
        import captura
        captura.drenar_cauda = lambda *_a, **_k: 0            # controle negativo do A1b
    x, fonte = fala_para_tocar(a.segundos + 5, a.fala)
    if x is None:
        print(f"a fala nao rendeu audio nenhum: {a.fala}")
        return 2
    bufs, glitches, Contado = instrumentar(reco)
    print(f"fala: {fonte.name} | carga: {a.carga} | {a.segundos:.0f} s | a1="
          f"{'sim' if hasattr(reco, 'CAP_BUFFER_S') else 'nao'}"
          f"{' | SEM DRENO' if a.sem_dreno else ''}")
    print(f"*** vai TOCAR som pelo alto-falante por ~{a.segundos:.0f} s ***")
    r = Contado()
    marcas = {}
    res = gravar(a, reco, r, x, Player, OUT, pastas, antes, marcas=marcas)
    if res is None:
        print("nao iniciou")
        return 1
    return laudo(a, reco, r, res, atraso_do_mp3, bufs, glitches, marcas)


def cauda_pos_parar_ms(paradas, parada_ms, parar_s):
    """Quanto da ULTIMA parada do mic cai DEPOIS do Parar, em ms (0 se a parada acabou antes).
    O thread do mic dorme `parada_ms` a partir de `paradas[-1]`; o Parar chega 0,1 s depois do
    inicio dela, e o thread acorda ~0,2 s depois do Parar. O dreno (A1b) entrega ao mic tudo o
    que o WASAPI produziu ate ali, inclusive esses ~0,2 s que o sistema (cortado no Parar) nao
    tem: `deficit_mic_ms` fica perto de -cauda, nao de 0. Sem dreno o mic perde a parada toda."""
    if not paradas or parar_s is None:
        return None
    return max(0.0, (paradas[-1] + parada_ms / 1000.0 - parar_s) * 1000.0)


def laudo(a, reco, r, res, atraso_do_mp3, bufs, glitches, marcas=None):
    path, cpu, stop_ms, valida, paradas, erro = res
    if path is None:                                          # adendo (1): conta como falha
        print(f"D1 carga={a.carga} motor=python cpu_medio={cpu:.0f} glitches="
              f"{glitches['mic'] + glitches['sys']} glitch_mic={glitches['mic']} "
              f"glitch_sys={glitches['sys']} stop_ms={stop_ms:.0f} "
              f"dreno={'nao' if a.sem_dreno else 'sim'} erro={erro} valida=nao GATE=FALHOU")
        return 1
    todas, conf = atraso_do_mp3(path, jan_s=JAN_S)
    todas = todas or []
    acima_s, maior_s = contar_trechos(todas, reco.ALIGN_Q_MIN)
    pior = max(conf, key=lambda j: abs(j[1]))[1] / 16.0 if conf else float("nan")
    gate = veredito(len(todas), len(conf), maior_s) if valida else "INCONCLUSIVO"
    deficit = (r.n_sys - r.n_mic) / 48.0
    print("residual por janela de 5 s (ms; * = q baixo): " + " ".join(
        f"{d / 16:+.0f}{'' if q >= reco.ALIGN_Q_MIN else '*'}" for _t, d, q in todas))
    if paradas:
        print(f"paradas do mic em (s): {paradas}")
    if not a.guardar:
        path.unlink(missing_ok=True)
    cauda = (cauda_pos_parar_ms(paradas, a.parada_ms, (marcas or {}).get("parar_s"))
             if a.carga == "parada" else None)
    extra = (f"cauda_pos_parar_ms={cauda:.0f} deficit_corrigido_ms={deficit + cauda:+.0f} "
             if cauda is not None else "")
    print(f"D1 carga={a.carga} motor=python cpu_medio={cpu:.0f} "
          f"pior_ms={pior:+.0f} seg_acima_50ms={acima_s:.0f} "
          f"maior_trecho_acima_50ms_s={maior_s:.0f} "
          f"glitches={glitches['mic'] + glitches['sys']} glitch_mic={glitches['mic']} "
          f"glitch_sys={glitches['sys']} deficit_mic_ms={deficit:+.0f} {extra}"
          f"janelas_conf={len(conf)}/{len(todas)} buf={bufs.get('mic', 'na')}/"
          f"{bufs.get('sys', 'na')} stop_ms={stop_ms:.0f} "
          f"dreno={'nao' if a.sem_dreno else 'sim'} valida={'sim' if valida else 'nao'} "
          f"GATE={gate}")
    return {"PASSOU": 0, "REPROVOU": 1}.get(gate, 2)


if __name__ == "__main__":
    sys.exit(main())
