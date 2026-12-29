#!/usr/bin/env bash
# Noite do #17: regra F5-D9 inteira, base x depois, so som sintetico (o mesmo roteiro da noite de 18/11).
# Uso: noite.sh <pasta de trabalho> <fase> [fala] [HHMM limite]
#   pasta: tem base/ e dep/ (git archive), base.commit, dep.commit e diag_relogio.py; o log vai em noite.log
#   fase = sinal | rodadas | repouso | diag ; fala = wav sintetico (gera_sinal.py) ; limite = nenhuma corrida comeca depois (padrao 0540)
# Para sozinho: no limite, se o app estiver gravando (a propria ferramenta recusa ou aborta) e mata carga que sobrar.
# Nenhuma corrida comeca antes das 04h00 (a autorizacao e a janela das 04h00 as 06h00); a fase `repouso` roda as duas
# provas de repouso (test_gravacao_real.py 30 e test_gravacao_alinhada.py 50, so sintetico) dentro da janela.
S="$1"
FASE="$2"
FALA="${3:-sintetica}"
LIMITE="${4:-0540}"
LOG="$S/noite.log"

sobra() {   # mata carga que sobrou; conta pela linha de comando (python.exe com 'while True' ou o filho que toca o som: toca_processo)
  powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -match 'while True|toca_processo' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force; \$_.ProcessId }" | wc -l
}

case "$LIMITE" in [0-9][0-9][0-9][0-9]) ;; *) echo "limite invalido ($LIMITE): use HHMM, ex. 0540"; exit 2;; esac

dentro_da_janela() {   # som so das 04h00 as 06h00 (a autorizacao do Gabriel) e nenhuma corrida comeca depois do limite
  # RECO_PODE_AGORA=1: o Gabriel liberou a prova fora da janela, por escrito no chat (26/11 ~13h30: «Sim, pode rodar agora»).
  [ "${RECO_PODE_AGORA:-}" = 1 ] && return 0
  local h; h=$(date +%H%M)
  [ "$h" -ge 0400 ] && [ "$h" -lt 0600 ] && [ "$h" -lt "$LIMITE" ]
}

corrida() {   # corrida <base|dep> <segundos> <args...>; `--carga cpu` com cpu_medio < 90 refaz UMA vez (regra F5-D9)
  local antes; antes=$(wc -l < "$LOG" 2>/dev/null || echo 0)
  corrida_uma "$@"; local rc=$?
  if [ "$rc" -eq 0 ]; then
    case " $* " in *" --carga cpu "*)
      local m   # so as linhas desta corrida: uma corrida que quebrou sem D1 nao herda o numero da anterior
      m=$(tail -n +$((antes + 1)) "$LOG" | grep -o 'D1 carga=cpu motor=python cpu_medio=[0-9]*' | tail -n 1)
      m=${m##*=}
      if [ -n "$m" ] && [ "$m" -lt 90 ]; then
        echo "REFAZ: cpu_medio=$m abaixo de 90; a regra F5-D9 manda refazer a corrida uma vez (as duas linhas ficam)" >> "$LOG"
        corrida_uma "$@"; rc=$?
      fi;;
    esac
  fi
  return $rc
}

corrida_uma() {   # corrida_uma <base|dep> <segundos> <args...>
  local copia="$1"; shift
  if ! dentro_da_janela; then
    echo "PARADA: fora da janela (04h00 ate $LIMITE, antes das 06h00; agora $(date +%H%M)): corrida nao comeca" >> "$LOG"; return 99
  fi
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

repouso() {   # as duas provas de repouso, na copia `dep`, so dentro da janela (nenhuma comeca depois das 05h50)
  # O que cada uma toca (lido em 25/11): `test_gravacao_real.py 30` grava pelo mic e pelo loopback SEM tocar
  # nada (MP3 em tools/ da copia, apagado no fim); `test_gravacao_alinhada.py 50 sintetica --pode-tocar` toca o
  # sinal sintetico (nunca arquivo, nunca Documents/Reco) e apaga o MP3. Nenhuma tem a trava de horario nem a do app
  # gravando da ferramenta de carga: aqui vai a das 04h00 as 05h50 e a de Documents/Reco sem mudanca em 5 min (so a data).
  local h; h=$(date +%H%M)
  if [ "${RECO_PODE_AGORA:-}" != 1 ] && { [ "$h" -lt 0400 ] || [ "$h" -ge 0550 ]; }; then
    echo "PARADA: repouso fora da janela das 04h00 as 05h50 (agora $h)" >> "$LOG"; return 97
  fi
  reco_mexeu() { [ -n "$(find "$HOME/Documents/Reco" -maxdepth 1 -type f -mmin -5 2>/dev/null | head -n 1)" ]; }
  if reco_mexeu; then
    echo "PARADA: algo mudou em Documents/Reco nos ultimos 5 min (o app gravando?): repouso nao roda" >> "$LOG"; return 98
  fi
  echo "### $(date +%H:%M:%S) dep repouso: test_gravacao_real.py 30" >> "$LOG"
  (cd "$S/dep" && timeout 180 python tools/test_gravacao_real.py 30 >> "$LOG" 2>&1)
  echo "rc=$? sobras_mortas=$(sobra)" >> "$LOG"
  if [ "$(date +%H%M)" -ge 0555 ]; then echo "PARADA: passou de 05h55, alinhada nao comeca" >> "$LOG"; return 99; fi
  if reco_mexeu; then
    echo "PARADA: Documents/Reco mudou durante a 1a prova (o app gravando?): alinhada nao roda" >> "$LOG"; return 98
  fi
  echo "### $(date +%H:%M:%S) dep repouso: test_gravacao_alinhada.py 50 sintetica" >> "$LOG"
  (cd "$S/dep" && timeout 240 python tools/test_gravacao_alinhada.py 50 sintetica --pode-tocar >> "$LOG" 2>&1)
  echo "rc=$? sobras_mortas=$(sobra)" >> "$LOG"
}

diag() {   # 26/11, SO diagnostico (sem criterio): 2 corridas `cpu` do depois SO com os 14 soltos (sem os presos), a carga de
  # 25/11 (cpu_medio abaixo de 90 de proposito: por isso `corrida_uma`, que nao refaz). Compara a pausa com e sem os presos.
  for _ in 1 2; do RECO_CARGA_SEM_PRESOS=1 corrida_uma dep 180 --carga cpu || return $?; done
}

diagnostico() {   # 26/11 (de tarde, a pedido do Gabriel): SO achar a causa da pausa; sem criterio, sem refazer
  corrida_uma dep 180 --carga cpu || return $?
  corrida_uma dep 180 --carga cpu || return $?
  RECO_CARGA_SEM_PRESOS=1 corrida_uma dep 180 --carga cpu || return $?
  RECO_CARGA_SEM_PRESOS=1 corrida_uma dep 180 --carga cpu || return $?
  corrida_uma dep 180 --carga gil || return $?
}

real30() {   # a prova de repouso de 30 s (so grava, nao toca nada) na base e no depois, para ver se o -0,34 s e regressao
  reco_mexeu() { [ -n "$(find "$HOME/Documents/Reco" -maxdepth 1 -type f -mmin -5 2>/dev/null | head -n 1)" ]; }
  for c in dep base dep base dep base dep base dep base dep base; do   # 6 pares (Adendo 8, 27/11): 12 amostras
    if ! dentro_da_janela; then echo "PARADA: fora da janela (agora $(date +%H%M)): real30 nao roda" >> "$LOG"; return 99; fi
    if reco_mexeu; then echo "PARADA: algo mudou em Documents/Reco nos ultimos 5 min: real30 nao roda" >> "$LOG"; return 98; fi
    echo "### $(date +%H:%M:%S) $c repouso: test_gravacao_real.py 30" >> "$LOG"
    (cd "$S/$c" && timeout 180 python tools/test_gravacao_real.py 30 >> "$LOG" 2>&1)
    echo "rc=$? sobras_mortas=$(sobra)" >> "$LOG"
  done
}

if [ "$FASE" = sinal ]; then
  corrida dep 60 --carga nenhuma
  echo "SINAL FIM" >> "$LOG"
elif [ "$FASE" = rodadas ]; then
  rodada base && rodada dep
  echo "NOITE FIM rc=$? $(date +%H:%M:%S)" >> "$LOG"
elif [ "$FASE" = diagnostico ]; then
  diagnostico
  echo "DIAGNOSTICO FIM rc=$? $(date +%H:%M:%S)" >> "$LOG"
elif [ "$FASE" = real30 ]; then
  real30
  echo "REAL30 FIM rc=$? $(date +%H:%M:%S)" >> "$LOG"
elif [ "$FASE" = diag ]; then
  diag
  echo "DIAG FIM rc=$? $(date +%H:%M:%S)" >> "$LOG"
elif [ "$FASE" = repouso ]; then
  repouso
  echo "REPOUSO FIM rc=$? $(date +%H:%M:%S)" >> "$LOG"
fi
