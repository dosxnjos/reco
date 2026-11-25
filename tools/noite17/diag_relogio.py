"""Roda tools/test_gravacao_sob_carga.py de uma copia e, no fim, imprime os contadores do
captura.Relogio (A2) por canal: emitidos, inventados (= buraco_s de zeros de buraco real, no
`_acertar`, + espera_s de zeros inventados apos SILENCIO_S sem pacote, no `_inventar`), cortados,
o maior atraso de leitura de um pacote (lag_max_ms: leitor preso) e os primeiros zeros acima de
100 ms (segundo, tipo, duracao). Copia sem esses contadores (a da 18/11) imprime so os tres
primeiros; sem A2 imprime "sem Relogio". Nada muda no codigo do Reco.
Uso: python diag_relogio.py <raiz da copia> <args da ferramenta...>"""
import sys
import threading
from pathlib import Path

raiz = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(raiz / "tools"))
sys.path.insert(0, str(raiz))

REL = []
try:
    import captura
    _init = captura.Relogio.__init__

    def init(self, *a, **k):
        _init(self, *a, **k)
        nome = getattr(getattr(threading.current_thread(), "_target", None), "__name__", "")
        REL.append(("mic" if "mic" in nome else "sys", self))
    captura.Relogio.__init__ = init
except (ImportError, AttributeError):
    captura = None

import test_gravacao_sob_carga as t  # noqa: E402

sys.argv = ["test_gravacao_sob_carga.py"] + sys.argv[2:]
try:
    rc = t.main()
finally:
    if not REL:
        print("RELOGIO sem Relogio nesta copia", flush=True)
    for canal, r in REL:
        # as 3 primeiras chaves são as da noite de 18/11 (inventados_s = buraco_s + espera_s)
        linha = (f"RELOGIO {canal} emitidos_s={r.emitidos / r.sr:.1f} inventados_s={r.inventados / r.sr:.2f} "
                 f"cortados_s={r.cortados / r.sr:.2f}")
        if hasattr(r, "buracos"):                       # copia da noite de 18/11: so as tres de cima
            linha += (f" buraco_s={r.buracos / r.sr:.2f} espera_s={r.esperas / r.sr:.2f} "
                      f"lag_max_ms={r.lag_max_ns / 1e6:.0f} eventos={r.eventos[:12]}")
        if hasattr(r, "descont"):                       # 25/11 (2a): hora, tamanho e salto de cada marca
            linha += f" avisos={r.n_descont} descont={r.descont[:12]}"
        print(linha, flush=True)
sys.exit(rc if isinstance(rc, int) else 0)
