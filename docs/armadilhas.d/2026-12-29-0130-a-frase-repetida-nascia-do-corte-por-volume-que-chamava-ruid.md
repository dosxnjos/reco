---
titulo: A frase repetida nascia do corte por volume, que chamava ruído de voz
data: 2026-12-29
---
**Sintoma:** a transcrição trazia uma frase curta que ninguém disse, repetida várias vezes seguidas, e
perdia falas reais ao redor dela.

**Causa:** o corte de trechos é por volume (energia). Ruído passa por voz, o Whisper inventa texto para ele,
e as últimas palavras inventadas vão como contexto para a janela seguinte, que repete ou cai em laço (e o
laço era descartado).

**Conserto (0.3.4):** o corte continua por volume; o Silero (ONNX, pelo OpenVINO) julga cada janela pronta:
tira enchimento sem voz, refaz sem contexto a janela com voz que só voltou enchimento e a janela em laço.

**Não desfazer:**
- Não usar o Silero para cortar o áudio: ver a armadilha de 30/12/2026.
- Janela em laço é refeita **sem contexto** antes de descartar; se insistir, o texto ganha
  `[trecho não transcrito, mm:ss a mm:ss]` em vez de um buraco calado.
- Sem o arquivo do modelo nada é julgado, **sem erro na tela**: ao mexer no empacotamento, conferir que
  `assets/vad` está no motor congelado.
