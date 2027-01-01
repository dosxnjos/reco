---
titulo: O Cohere Nano escreve outro texto quando a versão do onnxruntime muda
data: 2027-01-01
---
**Sintoma:** o mesmo modelo, o mesmo áudio e o mesmo preparo devolvem palavras diferentes do `onnx-asr`: em 284
trechos, 31 com `onnxruntime` 1.27.0 e 36 pelo OpenVINO, que ainda ia a ~5,7 GB de memória contra ~1 GB.

**Causa:** o grafo int8 não é reprodutível entre motores nem entre versões; uma diferença pequena num passo muda a
palavra escolhida e o resto da frase segue por outro caminho. Com a 1.32.0, a do teste ouvido, saíram 284 de 284 iguais.

**O que fazer:** a versão fica fixa (`requirements.txt`, `setup.ps1`, `build.ps1`). Antes de trocá-la, rode
`tools/comparar_nano.py` e trate diferença como mudança de qualidade, não como atualização.
