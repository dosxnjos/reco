#!/usr/bin/env bash
# Noite do #17: regra F5-D9 inteira, base x depois, so som sintetico (o mesmo roteiro da noite de 18/11).
# Uso: noite.sh <pasta de trabalho> <fase> [fala] [HHMM limite]
#   pasta: tem base/ e dep/ (git archive), base.commit, dep.commit e diag_relogio.py; o log vai em noite.log
#   fase = sinal | rodadas ; fala = wav sintetico (gera_sinal.py) ; limite = nenhuma corrida comeca depois (padrao 0540)
# Para sozinho: no limite, se o app estiver gravando (a propria ferramenta recusa ou aborta) e mata carga que sobrar.
S="$1"
FASE="$2"
FALA="${3:-sintetica}"
LIMITE="${4:-0540}"
LOG="$S/noite.log"

sobra() {   # mata carga que sobrou; conta pela linha de comando (python.exe com 'while True' ou o filho que toca o som: toca_processo)
  powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -match 'while True|toca_processo' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force; \$_.ProcessId }" | wc -l
}

passou_da_hora() {   # nenhuma corrida comeca do limite ate 12:00
  h=$(date +%H%M); [ "$h" -ge "$LIMITE" ] && [ "$h" -lt 1200 ]
}

corrida() {   # corrida <base|dep> <segundos> <args...>
  local copia="$1"; shift
  if passou_da_hora; then echo "PARADA: passou de $LIMITE, corrida nao comeca" >> "$LOG"; return 99; fi
  echo "### $(date +%H:%M:%S) $copia $*" >> "$LOG"
  (cd "$S/$copia" && python "$S/diag_relogio.py" "$S/$copia" "$@" --fala "$FALA" --pode-tocar >> "$LOG" 2>&1)
  local rc=$?
  echo "rc=$rc sobras_mortas=$(sobra)" >> "$LOG"
  if tail -n 30 "$LOG" | grep -q "o app esta gravando"; then
    echo "PARADA: o app do Gabriel estava gravando" >> "$LOG"; return 98
  fi
  return 0
}

rodada() {   # rodada <base|dep>
  local c="$1"
  echo "rodada $c commit=$(cat "$S/$c.commit") fala=$(basename "$FALA") inicio=$(date +%H:%M:%S)" >> "$LOG"
  for spec in cpu gil cpu gil cpu gil cpu cpu; do
    corrida "$c" 180 --carga "$spec" || return $?
  done
  corrida "$c" 60 --carga nenhuma || return $?
  for _ in 1 2 3; do corrida "$c" 60 --carga parada --parada-ms 300 || return $?; done
  if [ "$c" = dep ]; then
    for _ in 1 2; do corrida "$c" 60 --carga parada --parada-ms 300 --sem-dreno || return $?; done
  fi
  echo "fim=$(date +%H:%M:%S)" >> "$LOG"
}

if [ "$FASE" = sinal ]; then
  corrida dep 60 --carga nenhuma
  echo "SINAL FIM" >> "$LOG"
elif [ "$FASE" = rodadas ]; then
  rodada base && rodada dep
  echo "NOITE FIM rc=$? $(date +%H:%M:%S)" >> "$LOG"
fi
