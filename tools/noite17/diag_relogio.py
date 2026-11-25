"""Roda tools/test_gravacao_sob_carga.py de uma copia e, no fim, imprime os contadores do
captura.Relogio (A2) por canal: emitidos, inventados e cortados. Na copia sem A2 imprime
"sem Relogio". Nada muda no codigo do Reco.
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
        print(f"RELOGIO {canal} emitidos_s={r.emitidos / r.sr:.1f} inventados_s={r.inventados / r.sr:.2f} "
              f"cortados_s={r.cortados / r.sr:.2f}", flush=True)
sys.exit(rc if isinstance(rc, int) else 0)
