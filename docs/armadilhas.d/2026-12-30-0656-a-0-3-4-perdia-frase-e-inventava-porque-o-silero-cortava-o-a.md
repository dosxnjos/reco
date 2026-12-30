---
titulo: A 0.3.4 perdia frase e inventava porque o Silero cortava o áudio em outro lugar
data: 2026-12-30
---
**Sintoma:** a primeira 0.3.4 zerava a frase repetida, mas em trechos de 3 min perdia frase real que a 0.3.3
escrevia e inventava texto novo (até em outra língua).

**Causa** (medida sem transcrever, só com Silero, volume e antieco):
- Cortar pelo Silero muda **todas** as janelas, também as de fala firme. O Whisper responde diferente a cada
  janela nova, e o contexto leva a mudança adiante. Foi a origem do texto inventado.
- A ponta que o volume aceitava e o Silero não virava pedaço solto, tentado uma vez, sem contexto, e
  descartado calado. A frase saía partida e o fim sumia.
- No microfone o Silero julgava o áudio **antes** do antieco: o eco do outro lado contava como voz. O Whisper
  recebe o áudio depois do antieco, onde essas janelas não têm voz nenhuma.

**Conserto:** janelas e contexto iguais aos da 0.3.3; o Silero só julga a janela pronta (`vad.ouvir`).

**Não desfazer:**
- Silero não corta, não junta e não reordena janela. `tools/test_vad.py` guarda (`mesmas_janelas`).
- O que se tira ou se refaz numa janela **não entra no contexto** da seguinte: o contexto é o que a 0.3.3
  levaria. Limpar o contexto parece melhor e muda o texto de tudo o que vem depois (ver `antiloop.py`).
- Pela voz, só sai o que é enchimento **e** não tem nenhum quadro de voz (p ≥ 0,5). Um «obrigado» ou «tchau»
  dito muito baixo ainda pode sair; e da 3ª cópia seguida de enchimento em diante sai mesmo com voz. São as
  duas perdas aceitas para não haver enchimento inventado nem em trinca.
- Laço em janela sem voz nenhuma não ganha aviso: não há fala para avisar.
- Julgar voz sempre no áudio que foi ao Whisper, nunca no canal cru.
