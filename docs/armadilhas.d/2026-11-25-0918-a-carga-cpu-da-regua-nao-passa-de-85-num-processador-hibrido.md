---
titulo: A carga cpu da régua não passa de 85% num processador híbrido: o Windows deixa parados os núcleos de baixo consumo
data: 2026-11-25
---
**Sintoma:** na noite de 25/11 as 10 corridas `--carga cpu` do #17 saíram com `cpu_medio` de 76 a 81 (base 76 a 78, depois 78 a 81)
contra o piso de 90 da regra F5-D9 («0 corridas `cpu` válidas»). Em 18/11 a mesma carga deu 91 e 92.

**Causa:** o PC é um Core Ultra 5 225H (14 núcleos lógicos: 4 P, 8 E e 2 de baixo consumo). Medido de dia, sem som, com
`NtQuerySystemInformation` por núcleo: com 14, 28 e 42 processos `while True: pass` soltos a carga ficou em 84, 84 e 85%, e
os núcleos lógicos **12 e 13 ficaram em 0%** nas três (o Windows só os usa para trabalho leve; carga sua, solta, não os
acorda). 12 de 14 núcleos dão no máximo ~86%; a noite de 18/11 chegou a 91 por acaso. Em outra medição a mesma carga solta
deu 90% e depois 87 e 88%: em regime os núcleos 0, 1, 10 e 11 oscilam de 12% a 100% entre janelas de 3 s (média 76 a 97).
Mais processos não resolvem, e um número fixo deles também não.

**O que fazer:** `test_gravacao_sob_carga.montar_carga("cpu")` solta os N processos de sempre e, medido o uso por núcleo
(`reforcar_carga`), prende UM extra a cada núcleo abaixo de 90% até a média passar de 95% (`ALVO_CPU`); 60 s de carga
medidos: 99,7 e 94,4%. `--autoteste` confere ≥ 92% em 5 s. **Não** prender a carga a todos os núcleos de saída: deu 100%,
mas é mais pesada que a régua pede (sem som, `DualRecorder` sobre o WASAPI falso, 20 s: 8 a 9 s de zeros e `stop()` de
3,3 s). Se `cpu_medio` ficar abaixo de 90 de novo, olhar primeiro o uso por núcleo e a linha `[carga cpu] …`: a régua mede se a
carga foi pesada, nunca se afrouxa ([adendo 5](../../roadmap/2026-11-16-issues-17-21-22-34.md)).
