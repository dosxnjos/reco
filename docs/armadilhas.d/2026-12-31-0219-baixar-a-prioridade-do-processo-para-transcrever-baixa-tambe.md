---
titulo: Baixar a prioridade do processo para transcrever baixa também quem está gravando
data: 2026-12-31
---
**Sintoma evitado:** transcrever com o «Modo de baixo uso» enquanto grava corta o áudio.

**Causa:** a prioridade é do processo, e o motor que transcreve é o mesmo que grava. A classe abaixo do normal
desce junto os threads que leem o microfone e o sistema.

**Conserto:** `captura.ler_canal` sobe o próprio thread (`priorizar_captura`); dentro do processo abaixo do
normal ele fica como um thread normal. A prioridade do processo só muda durante a transcrição em lote
(`nano.em_lote`) e volta ao fim.

**Não desfazer:** quem mexer na prioridade mantém o thread de captura acima. A prova sem som
(`tools/test_nano.py`) confere que a prioridade volta; **não** prova gravação sob carga.
