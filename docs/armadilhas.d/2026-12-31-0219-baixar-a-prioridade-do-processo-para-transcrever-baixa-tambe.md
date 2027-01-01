---
titulo: Baixar a prioridade do processo para transcrever baixa também quem está gravando
data: 2026-12-31
---
**Sintoma evitado:** transcrever com o «Modo de baixo uso» enquanto grava corta o áudio.

**Causa:** a prioridade é do processo, e o motor que transcreve é o mesmo que grava. A classe abaixo do normal
desce junto os threads que leem o microfone e o sistema.

**Conserto (01/01/2027):** o processo não muda mais de prioridade. Medido com o processador cheio, «abaixo do
normal» atrasou um thread com a prioridade da captura em até 7 s (o buffer aguenta ~1 s), porque o thread alto
espera o GIL de quem está sem processador; e 3 min de áudio foram de 38 s para 4 a 5 min. O «Modo de baixo uso» só
reduz os núcleos do Cohere Nano.

**Não desfazer:** não baixar a prioridade do processo que grava. A prova sem som não mede gravação sob carga.
