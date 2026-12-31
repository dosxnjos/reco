---
titulo: Texto em islandês no canal do microfone, com o idioma forçado em português
data: 2026-12-31
---
**Sintoma:** em gravação diarizada, o canal «Eu» traz frases curtas em islandês (com «ð» e «þ»), repetidas,
com a transcrição configurada em português. Igual na 0.3.3 e na 0.3.4.

**Causa provável** (medida só com Silero sobre as janelas já cortadas; a ligação entre cada janela e cada linha
é inferida):
- Sobra de eco: janelas do microfone que coincidem com fala do outro lado chegam ao Whisper com pouquíssima voz
  firme (abaixo de `MIN_FIRMES`), e ali ele inventa, mesmo com o idioma forçado.
- A regra da voz não as tira: o texto não é enchimento e há algum quadro com p ≥ 0,5. A escrita é latina, então
  o filtro de alfabeto também não pega.
- Suspeita, não medida: uma vez no contexto (`initial_prompt`), a frase puxa a repetição nas janelas seguintes.

**Conserto possível, ainda não feito:** tirar a frase com letra que não existe em pt, en nem pl («ð», «þ»)
quando a janela tem menos de `MIN_FIRMES` quadros firmes. Medir com o Whisper antes de ligar.

**Para quem puser o Whisper de reserva de outro modelo:** «a reserva entra se houver qualquer voz» traz o
islandês de volta nessas janelas; exigir `MIN_FIRMES` quadros firmes.
