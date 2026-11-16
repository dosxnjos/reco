"""D1: gravacao REAL sob carga. Mede o residual mic x sistema por janela de 5 s, as
descontinuidades do WASAPI por canal e o deficit de amostras do mic (#17).

    python tools/test_gravacao_sob_carga.py [segundos] --fala <arquivo.mp3>
        [--carga cpu|gil|parada|nenhuma] [--parada-ms 300] [--sem-dreno] [--guardar]
    python tools/test_gravacao_sob_carga.py --autoteste      (sem hardware)

Grava pelos dispositivos padrao com `reco.DualRecorder` (sem o app), tocando a fala
pelo alto-falante (`fala_para_tocar`/`toca`/`atraso_do_mp3` de
`tools/test_gravacao_alinhada.py`). `--fala` e obrigatorio: o padrao daquele script
pega o MP3 mais novo de Documents/Reco, que pode ser uma gravacao em curso.

Cargas: `cpu` = N processos `python -c "while True: pass"` (N = nucleos logicos); `gil` =
um thread Python no mesmo processo em trabalho puro (a disputa de GIL do modo ao vivo);
`parada` = o thread do MIC dorme `--parada-ms` a cada 15 s (pelo callback de nivel, que
roda nele) e 0,1 s antes do Parar: o que o buffer de 22 ms nao aguenta e o de 1 s aguenta
(A1), e a cauda que so o dreno salva (A1b; `--sem-dreno` e o controle negativo).

Linha final `D1 carga=<c> motor=python cpu_medio=<%> pior_ms=<x> seg_acima_50ms=<s>
maior_trecho_acima_50ms_s=<t> glitches=<g> ... GATE=<PASSOU|REPROVOU|INCONCLUSIVO>`
(regra de leitura: roadmap 2026-11-16-issues-17-21-22-34, passo 3). Gate do D1: nenhum
trecho acima de 50 ms por mais de 5 s seguidos; glitches podem ser > 0; menos da metade
das janelas com correlacao confiavel = INCONCLUSIVO. `deficit_mic_ms` = (amostras do
sistema - do mic) / 48: o que o mic perdeu. Nao roda se um MP3 de Documents/Reco mudou
nos ultimos 30 s (o app gravando) e aborta (`valida=nao`) se algum mudar no meio. Apaga
o MP3 no fim (`--guardar` mantem, em temp/). Sem emoji: o console daqui e cp1252.
"""
import argparse
import ctypes
import os, subprocess, sys
import threading
import time
import warnings
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tools"))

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


def tempos_cpu():
    ft = [ctypes.c_ulonglong() for _ in range(3)]          # idle, kernel, user
    ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(x) for x in ft])
    return [x.value for x in ft]


def cpu_pct(antes, depois):
    idle, kern, user = (b - a for a, b in zip(antes, depois, strict=True))
    return 100.0 * (1.0 - idle / (kern + user)) if kern + user else 0.0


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
    print(f"autoteste: falhas {falhas}")
    return 1 if falhas else 0


def montar_carga(carga, parar):
    """Liga a carga e devolve a funcao que a desliga."""
    if carga == "cpu":
        procs = [subprocess.Popen([sys.executable, "-c", "while True: pass"])
                 for _ in range(os.cpu_count() or 1)]

        def desliga():
            for p in procs:
                p.kill()
            for p in procs:
                p.wait(timeout=10)
        return desliga
    if carga == "gil":
        def queima():
            while not parar.is_set():
                sum(i * i for i in range(5000))
        th = threading.Thread(target=queima, daemon=True)
        th.start()
        return lambda: th.join(timeout=5)
    return lambda: None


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


def gravar(a, reco, rec, x, toca, out, pastas, antes):
    parar, t0_ref, paradas = threading.Event(), [None], []
    on_level = (nivel_com_parada(a.segundos, a.parada_ms / 1000, t0_ref, paradas)
                if a.carga == "parada" else None)
    desliga = montar_carga(a.carga, parar)
    time.sleep(2.0 if a.carga == "cpu" else 0.0)              # a carga pega antes de gravar
    rec.start(reco.default_mic_id(), reco.default_speaker_id(), on_level=on_level,
              on_error=lambda k, m: print(f"  [erro {k}] {m}"), out_sr=reco.OUT_SR,
              out_channels=reco.OUT_CH, bitrate=reco.MP3_BR, out_dir=out)
    if not rec.recording:
        desliga()
        return None
    threading.Thread(target=toca, args=(x, parar), daemon=True).start()
    c0 = tempos_cpu()
    t0_ref[0] = time.perf_counter()
    valida = esperar(a.segundos, pastas, antes)
    cpu = cpu_pct(c0, tempos_cpu())
    ts = time.perf_counter()
    path = rec.stop()
    stop_ms = (time.perf_counter() - ts) * 1000
    parar.set()
    desliga()
    return path, cpu, stop_ms, valida and estado_pasta(pastas) == antes, paradas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("segundos", nargs="?", type=float, default=180.0)
    ap.add_argument("--fala")
    ap.add_argument("--carga", choices=["cpu", "gil", "parada", "nenhuma"], default="nenhuma")
    ap.add_argument("--parada-ms", type=float, default=300.0)
    ap.add_argument("--sem-dreno", action="store_true")
    ap.add_argument("--guardar", action="store_true")
    ap.add_argument("--autoteste", action="store_true")
    a = ap.parse_args()
    if a.autoteste:
        return autoteste()
    if not a.fala or not Path(a.fala).is_file():
        print("passe --fala <arquivo.mp3> (fechado, fora de Documents/Reco de preferencia)")
        return 2
    from test_gravacao_alinhada import OUT, atraso_do_mp3, fala_para_tocar, toca

    import reco
    pastas = [reco.default_output_dir()]
    antes = estado_pasta(pastas)
    if any(time.time() - mt < 30 for _, mt in antes.values()):
        print("um MP3 de Documents/Reco mudou nos ultimos 30 s: o app esta gravando; nao meco")
        return 2
    if a.sem_dreno:
        import captura
        captura.drenar_cauda = lambda *_a, **_k: 0            # controle negativo do A1b
    bufs, glitches, Contado = instrumentar(reco)
    x, fonte = fala_para_tocar(a.segundos + 5)
    print(f"fala: {fonte.name} | carga: {a.carga} | {a.segundos:.0f} s | a1="
          f"{'sim' if hasattr(reco, 'CAP_BUFFER_S') else 'nao'}"
          f"{' | SEM DRENO' if a.sem_dreno else ''}")
    print(f"*** vai TOCAR som pelo alto-falante por ~{a.segundos:.0f} s ***")
    r = Contado()
    res = gravar(a, reco, r, x, toca, OUT, pastas, antes)
    if res is None:
        print("nao iniciou")
        return 1
    return laudo(a, reco, r, res, atraso_do_mp3, bufs, glitches)


def laudo(a, reco, r, res, atraso_do_mp3, bufs, glitches):
    path, cpu, stop_ms, valida, paradas = res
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
    print(f"D1 carga={a.carga} motor=python cpu_medio={cpu:.0f} "
          f"pior_ms={pior:+.0f} seg_acima_50ms={acima_s:.0f} "
          f"maior_trecho_acima_50ms_s={maior_s:.0f} "
          f"glitches={glitches['mic'] + glitches['sys']} glitch_mic={glitches['mic']} "
          f"glitch_sys={glitches['sys']} deficit_mic_ms={deficit:+.0f} "
          f"janelas_conf={len(conf)}/{len(todas)} buf={bufs.get('mic', 'na')}/"
          f"{bufs.get('sys', 'na')} stop_ms={stop_ms:.0f} "
          f"dreno={'nao' if a.sem_dreno else 'sim'} valida={'sim' if valida else 'nao'} "
          f"GATE={gate}")
    return {"PASSOU": 0, "REPROVOU": 1}.get(gate, 2)


if __name__ == "__main__":
    sys.exit(main())
