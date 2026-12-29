---
titulo: A transcrição inteira quebrava com 'noverlap must be less than nperseg' quando sobrava um pedaço curto no cancel_echo
data: 2026-11-26
---
**Sintoma:** a gravação de 9 min de 26/11 15:04 (MP3 inteiro, 541,8 s, duração do header igual à decodificada) não transcrevia:
parava em ~10% com `[erro] <arquivo>: noverlap must be less than nperseg` (e um aviso do scipy: `nperseg = 1024 is greater than
input length = 640`). Nada de áudio perdido; só o texto não saía.

**Causa:** `cancel_echo` (reco.py) chama `scipy.signal.stft` com `nperseg=1024` (nfft). Um pedaço menor que isso quebra o `stft`: o
`noverlap` fica maior que o tamanho do sinal. Dois lugares mandam pedaço curto: o resto da última janela de 30 s
(`window = audio[i:i + step]`) e, no caminho com VAD, um grupo de fala curto recortado (`np.concatenate` das `partes`). Uma
exceção ali derruba a transcrição inteira, não só o pedaço.

**O que fazer:** `cancel_echo` volta o mic como entrou quando `min(mic.size, ref.size) < nfft` (menos de 64 ms a 16 kHz: não há eco a
cancelar). A guarda substitui a de pedaço vazio, sem linha a mais no `reco.py`. Prova sem som: `tools/test_aec_curto.py`
(com 1, 640 e 1023 amostras). Até 768 amostras o scipy diz `noverlap must be less than nperseg`; de 769 a 1023 a mensagem é
outra (`operands could not be broadcast together`).
