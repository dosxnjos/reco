#!/usr/bin/env bash
# Prepara a pasta de trabalho da noite do #17 (sem som, sem dispositivo): base/ e dep/ por `git archive`, a
# ferramenta do topo do ramo copiada para dentro de base/tools/, o diag_relogio.py e o sinal sintetico.
# Uso: bash preparar.sh <pasta de trabalho> [repo = a copia issues-reco]
# Base = origin/master (0.3.2, sem fetch); depois = o topo do ramo (HEAD) da copia. O git deste PC converte LF em
# CRLF: o noite.sh vai para a pasta sem CR. O sinal e gerado SEM `python -I` (o scipy mora no site do usuario).
set -e
S="$1"
REPO="${2:-C:/Dev/reco/.claude/worktrees/issues-reco}"
[ -n "$S" ] || { echo "uso: preparar.sh <pasta> [repo]"; exit 2; }
mkdir -p "$S"
rm -rf "$S/base" "$S/dep"
mkdir -p "$S/base" "$S/dep"
git -C "$REPO" archive origin/master | tar -x -C "$S/base"
git -C "$REPO" rev-parse origin/master > "$S/base.commit"
git -C "$REPO" archive HEAD | tar -x -C "$S/dep"
git -C "$REPO" rev-parse HEAD > "$S/dep.commit"
# a ferramenta da noite e a do topo do ramo, nas duas copias (base e depois usam a mesma)
for f in test_gravacao_sob_carga.py test_gravacao_alinhada.py toca_processo.py carga_cpu.py; do cp "$S/dep/tools/$f" "$S/base/tools/$f"; done
cp "$S/dep/tools/noite17/diag_relogio.py" "$S/diag_relogio.py"
tr -d '\r' < "$S/dep/tools/noite17/noite.sh" > "$S/noite.sh"
python "$S/dep/tools/noite17/gera_sinal.py" "$S/sinal-denso.wav"
echo "base=$(cat "$S/base.commit") dep=$(cat "$S/dep.commit") pasta=$S"
