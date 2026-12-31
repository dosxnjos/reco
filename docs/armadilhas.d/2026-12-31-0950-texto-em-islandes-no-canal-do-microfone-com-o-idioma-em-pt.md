---
titulo: Texto em islandês no canal do microfone, com o idioma forçado em português
data: 2026-12-31
---
**Sintoma:** em gravação diarizada, o canal «Eu» traz frases curtas em islandês (com «ð» e «þ»), repetidas,
com a transcrição configurada em português. Igual na 0.3.3 e na 0.3.4.

**Causa, só em parte medida** (Silero sobre as janelas já cortadas, sem Whisper; a ligação entre cada janela e
cada linha é inferida pela ordem). Numa gravação de 3 min com 6 linhas assim:
- Quatro caem em janelas do microfone com pouquíssima voz firme (0 a 5 quadros, abaixo de `MIN_FIRMES`), em
  geral ao mesmo tempo que o outro lado fala: sobra de eco, onde o Whisper inventa mesmo com o idioma forçado.
- **Duas não:** uma janela com 35 quadros firmes e uma com fala clara (183), em que a frase inventada vem
  grudada antes da fala real. A voz não explica essas duas.
- Hipótese, só mensurável com o Whisper: uma vez no contexto (`initial_prompt`), a frase puxa a repetição.
- A regra da voz não tira nenhuma (não são enchimento e há quadro com p ≥ 0,5), e a escrita é latina.

**Conserto, ainda não feito nem testado:** tirar a frase com letra que não existe em pt, en nem pl («ð», «þ»),
sem depender de voz; para a causa no contexto, medir com o Whisper a mesma gravação sem levar a frase adiante.

**Para quem puser o Whisper de reserva de outro modelo:** exigir `MIN_FIRMES` quadros firmes evita a volta do
islandês nas janelas de fiapo, mas não na de 35 quadros.
