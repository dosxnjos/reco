"""Carga de CPU da medicao do #17 (`tools/test_gravacao_sob_carga.py`), fora dele por causa da trava de tamanho.

`montar_carga(carga, parar)` liga a carga (`cpu`, `gil`, outra = nenhuma) e devolve a funcao que a desliga;
`tempos_cpu`/`cpu_pct` medem o uso do sistema como a regra (GetSystemTimes). Sem som, sem dispositivo:
`python tools/carga_cpu.py` mede a carga `cpu` por 5 s e diz se chegou ao piso de 90% da regra F5-D9
(satura a CPU por ~20 s). Armadilha: docs/armadilhas.d/2026-11-25-0918-a-carga-cpu-da-regua-*.md.
"""
import ctypes
import os
import subprocess
import sys
import threading
import time

ALVO_CPU = 95.0          # a calibragem para aqui; o piso da regra e 90 (a medida e a mesma: GetSystemTimes).
#                          O uso solto varia de 76 a 97% entre janelas de 3 s (medido): 95 deixa folga para a media de 180 s
#                          sem prender a carga a todos os nucleos (isso e mais pesado que a regra pede).


def tempos_cpu():
    ft = [ctypes.c_ulonglong() for _ in range(3)]          # idle, kernel, user
    ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(x) for x in ft])
    return [x.value for x in ft]


def cpu_pct(antes, depois):
    idle, kern, user = (b - a for a, b in zip(antes, depois, strict=True))
    return 100.0 * (1.0 - idle / (kern + user)) if kern + user else 0.0


def nucleos_logicos():
    """Os nucleos logicos que este processo pode usar (mascara de afinidade do processo)."""
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                                         ctypes.POINTER(ctypes.c_size_t)]
    proc, sistema = ctypes.c_size_t(), ctypes.c_size_t()
    if not k.GetProcessAffinityMask(k.GetCurrentProcess(), ctypes.byref(proc), ctypes.byref(sistema)):
        return list(range(os.cpu_count() or 1))
    return [i for i in range(proc.value.bit_length()) if proc.value >> i & 1]


def prender_a_um_nucleo(pid, cpu):
    """Prende o processo `pid` ao nucleo logico `cpu`. False se o Windows recusar."""
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenProcess(0x0200, 0, pid)                      # PROCESS_SET_INFORMATION
    if not h:
        return False
    try:
        return bool(k.SetProcessAffinityMask(h, 1 << cpu))
    finally:
        k.CloseHandle(h)


class _SPPI(ctypes.Structure):          # SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION, 1 por nucleo logico
    _fields_ = [("Idle", ctypes.c_longlong), ("Kernel", ctypes.c_longlong), ("User", ctypes.c_longlong),
                ("Dpc", ctypes.c_longlong), ("Interrupt", ctypes.c_longlong), ("Cnt", ctypes.c_ulong),
                ("pad", ctypes.c_ulong)]


def _tempos_por_nucleo(n):
    a, r = (_SPPI * n)(), ctypes.c_ulong()
    if ctypes.windll.ntdll.NtQuerySystemInformation(8, a, ctypes.sizeof(a), ctypes.byref(r)) != 0:
        return None
    return [(x.Idle, x.Kernel + x.User) for x in a]


def uso_por_nucleo(janela_s=1.5):
    """Uso (%) de cada nucleo logico em `janela_s` s, ou None se o sistema nao responder."""
    n = os.cpu_count() or 1
    a = _tempos_por_nucleo(n)
    time.sleep(janela_s)
    b = _tempos_por_nucleo(n)
    if a is None or b is None:
        return None
    return [100.0 * (1 - (b[i][0] - a[i][0]) / max(1, b[i][1] - a[i][1])) for i in range(n)]


def reforcar_carga(procs, n):
    """Depois dos `n` processos soltos e de 2 s (a partida deles gasta CPU e inflaria a medida): enquanto o uso
    medio, em janelas de 2 s, estiver abaixo de `ALVO_CPU`, prende UM processo extra a cada nucleo abaixo de 90%
    (os 3 mais vazios por passada, ate 4 passadas). Devolve (extras presos, ultimo uso medio, recusados)."""
    presos, recusados, media = [], [], None
    if n > 1:
        time.sleep(2.0)
    for _ in range(4 if n > 1 else 0):
        uso = uso_por_nucleo(2.0)
        if uso is None:
            break
        media = sum(uso) / len(uso)
        novos = sorted((i for i, u in enumerate(uso) if u < 90.0 and i not in presos), key=lambda i: uso[i])
        if media >= ALVO_CPU or not novos:
            break
        for i in novos[:3]:
            p = subprocess.Popen([sys.executable, "-c", "while True: pass"])
            procs.append(p)
            (presos if prender_a_um_nucleo(p.pid, i) else recusados).append(i)
        time.sleep(1.0)                  # a partida dos extras tambem
    return presos, media, recusados


def montar_carga(carga, parar):
    """Liga a carga e devolve a funcao que a desliga.

    `cpu`: N processos soltos `while True: pass` (N = nucleos logicos, como em 18 e 25/11) e, medido o uso por
    nucleo, um processo extra PRESO a cada nucleo abaixo de 90%, ate o uso medio chegar a `ALVO_CPU`. Neste
    processador (Core Ultra 5 225H) os logicos 12 e 13, de baixo consumo, ficaram em 0% medido ate com 28
    processos soltos e a carga so chegava a 84-85% (e a 90% noutra medicao, com o resto do uso do Windows
    variando): `cpu_medio` ficou em 76 a 81 contra o piso de 90 da regra (25/11). Nao se prende a carga a TODOS
    os nucleos: isso tirou todo o tempo do gravador (sem som, WASAPI falso, 20 s: `stop()` de 3,3 s e 8 a 9 s de
    zeros), uma carga mais pesada que a de qualquer noite e que nenhum PC de uso tem. O texto `while True` na
    linha de comando e o que o `noite.sh` usa para matar sobra."""
    if carga == "cpu":
        n = len(nucleos_logicos())
        procs = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(n)]
        try:           # RECO_CARGA_SEM_PRESOS=1: so os soltos, a carga de 25/11 (diagnostico de 27/11; fica abaixo de 90)
            presos, media, recusados = (([], None, []) if os.environ.get("RECO_CARGA_SEM_PRESOS") == "1"
                                        else reforcar_carga(procs, n))
        except BaseException:                    # Ctrl-C, ctypes, Popen: nao deixa a carga viva sem dono
            for p in procs:
                p.kill()
            raise
        print(f"  [carga cpu] {n} processos soltos + {len(presos)} presos aos nucleos {presos}; uso medio na "
              f"calibragem {media if media is None else round(media)}%"
              + (f" (o Windows recusou prender em {recusados})" if recusados else ""))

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


def autoteste():
    """A carga `cpu` chega ao piso de 90% da regra neste PC (sem som, sem gravar nada). Devolve as falhas.
    Mede o PC, nao so o codigo: satura a CPU por ~20 s."""
    cpus = nucleos_logicos()
    desliga = montar_carga("cpu", threading.Event())
    try:
        time.sleep(1.0)
        c0 = tempos_cpu()
        time.sleep(5.0)
        cpu = cpu_pct(c0, tempos_cpu())
    finally:
        desliga()
    falhas = 0
    for cond, msg in ((len(cpus) == (os.cpu_count() or 1),
                       f"{len(cpus)} nucleos logicos na afinidade, {os.cpu_count()} no sistema"),
                      (cpu >= 90.0, f"carga cpu calibrada: {cpu:.0f}% em 5 s (piso da regra: 90)")):
        falhas += not cond
        print(("OK    " if cond else "FALHA ") + msg)
    return falhas


if __name__ == "__main__":
    n = autoteste()
    print(f"carga_cpu: falhas {n}")
    sys.exit(1 if n else 0)
