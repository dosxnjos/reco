---
titulo: A frase repetida nascia do corte por volume, que chamava ruído de voz
data: 2026-12-29
---
**Sintoma:** a transcrição trazia uma frase curta que ninguém disse, repetida várias vezes seguidas, e
perdia falas reais ao redor dela.

**Causa:** o corte de trechos era por volume (energia). Ruído passava por voz, o Whisper inventava texto
para ele, e as últimas palavras inventadas iam como contexto para a janela seguinte, que repetia.

**Conserto (0.3.4):** `vad.py` usa o Silero (ONNX, pelo OpenVINO) antes do Whisper, em lote e ao vivo.

**Não desfazer:**
- Trecho que só o volume aceita **não é jogado fora**: vai sozinho e sem contexto, e só o enchimento
  conhecido é descartado. Jogar fora perde fala baixa ou sussurrada.
- Grupo com poucos quadros firmes (`MIN_FIRMES`) recebe o mesmo tratamento: foi onde o enchimento sobrou.
- Esses pedaços vizinhos vão **juntos** numa chamada (até 28 s) e um laço neles não é refeito: um a um,
  ruído de fundo multiplicava as chamadas e uma gravação de 5 min levava mais de uma hora.
- Limiar 0,35/0,20 com histerese. Com 0,5 a fala baixa sumia.
- Janela em laço é refeita **sem contexto** antes de descartar; se insistir, o texto ganha
  `[trecho não transcrito, mm:ss a mm:ss]` em vez de um buraco calado.
- Sem o arquivo do modelo o app cai no corte por volume, **sem erro na tela**: ao mexer no
  empacotamento, conferir que `assets/vad` está no motor congelado.
