"""O Nano do app (`nano.py`, OpenVINO) dá o mesmo texto que o `onnx-asr`? Compara pedaço a pedaço.

A pasta de entrada tem `indice.json` (lista de {gravacao, quem, ini, parte, dur, wav}), os WAV mono de 16 kHz e um
`<gravacao>.nano.txt` por gravação, com uma linha `[mm:ss] quem (N s): texto` por pedaço, na ordem de (ini, parte),
escrito pelo `onnx-asr`. Nada é gravado na pasta nem sai da máquina; o texto só aparece com `--mostrar`.

    python tools/comparar_nano.py <pasta> <pasta-do-modelo> [--nucleos N]   →  "comparar nano: N pedaços, D diferentes"
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nano  # noqa: E402

LINHA = re.compile(r"^\[\d+:\d\d\] \S+ \(\d+ s\): ?(.*)$")


def audio(arq: Path) -> np.ndarray:
    with wave.open(str(arq), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def referencias(pasta: Path):
    """(wav, texto do onnx-asr), gravação a gravação, na ordem em que as linhas foram escritas."""
    indice = json.loads((pasta / "indice.json").read_text(encoding="utf-8"))
    for gravacao in dict.fromkeys(p["gravacao"] for p in indice):
        saida = pasta / f"{gravacao}.nano.txt"
        if not saida.exists():
            continue
        textos = [m.group(1) for ln in saida.read_text(encoding="utf-8").splitlines() if (m := LINHA.match(ln))]
        pedacos = sorted((p for p in indice if p["gravacao"] == gravacao), key=lambda p: (p["ini"], p["parte"]))
        if len(textos) != len(pedacos):
            raise SystemExit(f"{gravacao}: {len(textos)} linhas para {len(pedacos)} pedaços")
        yield from ((p["wav"], t.strip()) for p, t in zip(pedacos, textos, strict=True))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pasta", type=Path)
    ap.add_argument("modelo", type=Path)
    ap.add_argument("--nucleos", type=int, default=0)
    ap.add_argument("--mostrar", action="store_true", help="mostra os dois textos de cada diferença")
    a = ap.parse_args()
    vocab = nano.Vocabulario(a.modelo)
    runtime = nano.RuntimeOpenVINO(a.modelo, Path(tempfile.gettempdir()) / "reco-comparar-nano", a.nucleos)
    total = diferentes = 0
    t0 = time.monotonic()
    for wav, esperado in referencias(a.pasta):
        obtido = nano.decodificar(runtime, vocab, audio(a.pasta / wav), "pt")
        total += 1
        if obtido != esperado:
            diferentes += 1
            print(f"diferente: {wav}" + (f"\n  onnx-asr: {esperado}\n  app:      {obtido}" if a.mostrar else ""),
                  flush=True)
    print(f"comparar nano: {total} pedaços, {diferentes} diferentes, {time.monotonic() - t0:.0f} s")
    return 1 if diferentes or not total else 0


if __name__ == "__main__":
    sys.exit(main())
