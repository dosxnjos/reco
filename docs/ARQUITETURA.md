# Arquitetura do Reco — o que não é acidente

O que cada peça faz por dentro, com os números medidos e as consequências que
**não** devem ser "consertadas". Texto movido do `CLAUDE.md` em 12/09/2026, que
ficou só com a regra e o caminho — nada aqui foi reescrito.

- O que **parece** funcionar e não funciona: [ARMADILHAS.md](ARMADILHAS.md)
- Para que serve cada script de `tools/`: [TOOLS.md](TOOLS.md)
- Decisão, medição e alternativa descartada: `roadmap/`
  ([índice](../roadmap/README.md))

---

## Build

**App novo (o que se distribui desde a 0.3.0, 16/11/2026):** `powershell -ExecutionPolicy Bypass -File app\build.ps1`
congela o motor, gera a interface e roda o `tauri build`; a última linha é `Instalador: <caminho>` (NSIS por usuário,
`Reco_<versão>_x64-setup.exe` em `<CARGO_TARGET_DIR>\release\bundle\nsis`; nesta máquina `C:\pt`). Instalar no PC do
Gabriel: Reco fechado na bandeja e sem gravar (o `/S` fecha à força), `Start-Process <setup> -ArgumentList '/S' -Wait`;
os modelos na mesma pasta sobrevivem a instalar e desinstalar (Fase 4, passo 10).
- **Versão:** `tauri.conf.json`, `app/package.json`, `Cargo.toml` e o `APP_VERSION` do `reco.py` sobem juntos. O motor
  compara o release Latest do GitHub com o `APP_VERSION`: se ele ficar para trás, o app novo avisa "versão nova" para
  sempre.
- **Release:** o asset tem nome fixo `Reco-Windows-setup.exe`, para o link
  `releases/latest/download/Reco-Windows-setup.exe` do README valer em toda versão. Sem assinatura (SmartScreen avisa).
- **Volta ao app antigo:** procedimento exato no passo 16 do
  [roadmap da Fase 4](../roadmap/2026-11-11-melhoria-reco-em-rust-fase-4.md); a cópia congelada do Tk mora em
  `%LOCALAPPDATA%\Reco-reserva\Reco`.

**App velho (Tk, reserva):** o executável é `dist\Reco\Reco.exe` (PyInstaller, via `reco.spec`), pelo `build.ps1` da raiz.

- Build normal reaproveita `dist/`/`build/`; use `-Clean` para do zero.
- ⚠️ **`Reco.exe` aberto trava o build**: o PyInstaller falha limpando `dist\Reco\_internal`
  (`PermissionError: [WinError 5]` em `av\audio\codeccontext.pyd`) e o script sai com
  `ERROR: build failed`. Medido em 11/10/2026 (app do Gabriel aberto desde 10/10). Fechar o app
  antes; sessão de agente não mata o processo (é o app em uso dele).
- O modelo Whisper fica em `models\whisper-small-int8-ov`
  ([README do modelo](../models/whisper-small-int8-ov/README.md), bundlado, offline);
  se já existir, o build não rebaixa nem rebaixa.
- Warnings esperados e **inofensivos**: `openvino.torch`/`No module named 'torch'`
  (não usamos o frontend PyTorch). Não são erro de build.
- Ship: a pasta `dist\Reco\` inteira; rodar o `Reco.exe` de dentro dela.
- `build-win-portable.sh` (Toni Nowak, PR #7): o mesmo build do app **velho** (Tk, `reco.spec`) feito no Linux, com o
  Python de Windows e o PyInstaller sob Wine; sai `dist/Reco/` e `dist/Reco-portable-win11-x64.zip`. Sob Wine o
  `device=AUTO` quebra no `OpenCL.dll` falso do Wine (usar `CPU` lá). Não gera o app novo: esse é o `app/build.ps1`.

## Idiomas (pt, en, pl) (15/11/2026)

Três idiomas em todas as camadas desde o PR #7 de Toni Nowak (polonês), [plano](../roadmap/2026-11-15-polones-pr7.md).
Valor fora de `pt`/`en`/`pl` segue o de antes: inglês no Tk e no motor, português na interface nova e no casco.

| camada | onde mora o texto | conferência |
| --- | --- | --- |
| janela Tk | `t()`/`tf()` no `reco.py` com a chave em PT; `_TR_EN` no `reco.py`, `_TR_PL` em `i18n_pl.py` | `python tools/check_i18n.py` (faltantes EN e PL; mortas nos dois) |
| resumo IA | `PROMPT_RESUMO` (pt, en, pl) em `i18n_prompts.py`, re-exportado pelo `reco.py` | — |
| motor | `engine/reco_engine/lingua.py`: idioma do Whisper (`pt`/`pl`, senão `en`), prompt e prefixo da nota | `python tools/test_engine_protocol.py` |
| interface nova | `app/ui/src/i18n/{pt,en,pl}.ts` | `npm --prefix app run i18n:check` (chaves e `{marcadores}` iguais nas três) |
| casco | `enum Lingua` em `estado.rs`; textos da bandeja e dos avisos em `bandeja.rs`/`avisos.rs` | `cargo test` |

- **Arquivo e transcrição por idioma:** gravação `gravacao_reco_`/`recording_reco_`/`nagranie_reco_` (o token `reco`
  marca a gravação de dois canais), nota `nota`/`note`/`notatka`, rótulos `Eu`/`Me`/`Ja` e
  `Interlocutor(es)`/`Speaker(s)`/`Rozmówca(y)`. Quem reconhece transcrição diarizada pelo rótulo
  (`tools/transcrever.py`, `tools/pretriar_transcricoes.py`) aceita os três.
- **Transcrição vazia** grava `(no content recognized)` em todo idioma, de propósito: o motor e o
  `tools/paridade.py` a reconhecem por esse texto (D8 do plano).
- **Módulos irmãos do `reco.py`** (`i18n_pl.py`, `i18n_prompts.py`, `antiloop.py`, `captura.py`, `vad.py`): o `reco.py` está acima do teto da trava de
  tamanho e não cresce; o que entra de texto vai para módulo novo. Ele põe a própria pasta no `sys.path` antes de
  importá-los, porque `tools/` carregam o reco por caminho (`spec_from_file_location`); os dois specs do
  PyInstaller os listam em `hiddenimports`.

## MP3 por container: o bug, e o que não reintroduzir

Um MP3 sem o header `Xing`/`Info` não declara a duração, e todo player passa a
*estimá-la* pelo bitrate dos primeiros frames. Como a gravação começa em
silêncio (8 kbps) e depois sobe para ~90, a estimativa saía **até 9× maior** que
o real e o VLC mostrava o tempo restante pulando em vez de descer 1s por
segundo. Foi o bug corrigido em 28/07/2026 — o header é escrito pelo muxer no
`close()` do container, então **fechar o container não é opcional**.

Consequências práticas, para não reintroduzir o problema:

- **Não voltar para `lameenc`** (removido em 28/07): a API do python-lameenc não
  expõe `lame_get_lametag_frame`, então não há como escrever o header por ela.
- **ABR, não qscale.** O caminho `global_quality` do PyAV aplica um lowpass que
  corta tudo acima de ~4 kHz (medido: −46 dB e −72 dB nas bandas de 4-6k e 6-8k).
  Para voz é inaceitável e o Whisper piora junto. Use `bit_rate` + `{"abr": "1"}`.
- **Arquivo antigo com duração errada** se conserta por remux, sem re-encodar:
  `tools/reparar_duracao.py <pasta> --aplicar` (valida antes de substituir; sem
  `--aplicar` só relata). Rodado em 28/07/2026 nos 16 arquivos de `Documents\Reco`.

Medições e alternativas descartadas:
[roadmap/2026-07-28-duracao-mp3-e-salvamento-instantaneo.md](../roadmap/2026-07-28-duracao-mp3-e-salvamento-instantaneo.md).

## Arquitetura essencial (antes de mexer)

- **Formato fixo, não configurável:** 16 kHz estéreo (L=mic, R=sistema), 96 kbps
  ABR. É exatamente o que transcrição + diarização por canal + AEC precisam
  (`OUT_SR`/`OUT_CH`/`MP3_BR`). Não "melhorar" para mono/44.1k sem entender isso.
  (O `MP3_BR` era 128 e **não tinha efeito nenhum** — o LAME em `vbr_mtrh` ignora
  o mean bitrate; medido, os arquivos sempre saíram a ~92 kbps. 96 em ABR
  reproduz esse mesmo resultado, agora de propósito.)
- **Captura:** `soundcard` (WASAPI). `DualRecorder` roda um thread por canal,
  sincronizados por um `threading.Barrier` antes do `__enter__` dos streams.
  Pausar **continua lendo e descarta** os frames (não para o stream) para os dois
  canais caírem em lockstep e L/R não dessincronizarem.
  ⚠️ **Buffer de captura de 1 s e dreno da cauda (#17, 16/11/2026, `captura.py`).** O `blocksize` do
  `soundcard` é a *duração do buffer* que o WASAPI aloca: com `blocksize=CHUNK` (1024) eram 22 ms, e o thread
  que demorasse mais que isso (GIL, scheduler, GC, carga) perdia amostras sem aviso, gravadas como defasagem
  permanente. Que isso seja a causa do salto de 350-500 ms em 37% do acervo é **hipótese** do
  [roadmap do salto](../roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md), não medida: o D1 sob carga desta
  máquina saiu inconclusivo antes e depois. Os recorders pedem `CAP_BUFFER_S` = 1 s e seguem lendo
  em blocos de `CHUNK` (VU, ao vivo e latência iguais). Com o buffer grande, o que sobra nele no Parar seria
  descartado no `__exit__` (até 1 s com o thread atrasado): `ler_canal` drena a cauda antes, só enquanto o
  WASAPI tem pacote (`GetNextPacketSize > 0`; nunca `record(None)` com o buffer vazio, que fabrica zeros), com
  teto de 0,25 s e de 2 buffers, e engole erro do dreno para não virar falha de canal. Prova: só
  `tools/test_captura.py` (sem hardware, WASAPI falso). A prova em hardware (`tools/test_gravacao_sob_carga.py`)
  ficou **incompleta e com critério reprovado**: na carga `parada` o déficit do mic ficou a 148 ms do repouso
  (regra: < 30), o `--sem-dreno` não perdeu os ≥ 200 ms previstos, e sob `gil` as 3 corridas perderam a
  gravação (2 por morte do LAME). Números crus e o que falta (só com o «pode» do Gabriel, fala sintética):
  [roadmap das issues](../roadmap/2026-11-16-issues-17-21-22-34.md), passo 3.
  ⚠️ **GIL: outro thread Python no processo faz o gravador perder a gravação (#17, A3, 25/11/2026,
  `captura.gil_curto`).** Cada retomada de um thread depois de uma chamada externa (cffi do WASAPI, numpy,
  libmp3lame) espera até o intervalo de troca da GIL (5 ms por padrão); o leitor, o `_pump` e o codificador fazem
  dezenas por pacote e não acompanham o tempo real. Medido sem som (`tools/test_captura_gil.py`, WASAPI falso em
  tempo real, 30 s, um thread de carga em Python puro; a varredura sai com `--extras`): com 5, 2 e 1 ms o
  gravador perdeu a gravação (`NoAudioCaptured`) ou saiu com ~21 s dos 30, com 6 a 13 s de zeros no mic, 11 a 28 s
  no sistema e `stop()` de 3 a 27 s; com 0,5 e 0,25 ms (1 ou 3 threads de carga) saiu 30,0 s, zeros ≤ 0,02 s e
  `stop()` em 70 a 350 ms. `ler_canal` baixa o intervalo para `GIL_TROCA_S` = 0,25 ms (não se o Parar já veio) e o
  `close`/`discard` do arquivo o devolve. O `Relogio` (A2) guarda, por canal,
  `buracos` (zeros do salto de horário entre pacotes: silêncio ou o WASAPI descartou), `esperas` (zeros depois de
  2 s sem pacote), `cortados`, `lag_max_ns` (idade do pacote quando o leitor o pegou) e os primeiros `eventos`
  acima de 100 ms. Na ferramenta de hardware o som toca num processo à parte (`tools/toca_processo.py`): o player
  do `soundcard` (buffer de 42 ms) no mesmo processo da carga `gil` ficava sem a GIL e dava underrun (render falso,
  30 s: 1 sem carga, 27 só com a carga e 298 com a carga e 2 leitores, 4,7 s de silêncio), e o loopback gravava o
  buraco do próprio player.
  ⚠️ **A barreira sincroniza o INÍCIO dos streams, não o conteúdo** — o loopback
  entrega o primeiro bloco com um offset próprio, e como o `_pump` pareia por
  contagem de amostras, esse offset ficava gravado no arquivo (medido: +203 ms num
  arquivo, **−399 ms** noutro; o sinal varia). Desde 19/08/2026 o `_pump`
  **alinha** os canais: retém o pareamento nos primeiros ~10 s (até
  `ALIGN_DESISTE_S`=20 s), estima o offset por correlação cruzada
  (`estimar_offset`), descarta as amostras do canal adiantado, e reestima a cada
  `ALIGN_RECHECK_S`=60 s para acompanhar deriva de clock e jitter. Consequências
  que **não** são acidentes: o MP3 só começa a crescer ~10 s depois do start; sem
  eco medível (gravação de fone) o estado vai para `"tentando"` e a gravação segue
  sem alinhar, tentando de novo a cada minuto; `alinhamento()` expõe o estado para
  log/testes. Provas: `tools/test_alinhamento.py` (unitário, sem hardware) e
  `tools/test_gravacao_alinhada.py` (grava tocando áudio de verdade; gate: pior
  janela < 10 ms — medido −0,3 ms; desde 16/11 só com o «pode» do Gabriel, `--pode-tocar`
  e fala sintética). Alinhar **não** é processar o áudio: não há
  filtro nem ganho, só descarte de amostras.
- **Encode em streaming (desde 28/07/2026):** um terceiro thread (`_encode_loop`)
  drena os buffers dos dois canais a cada 200 ms, pareia **só o trecho que ambos
  já entregaram** (`_pump`) e alimenta o `MP3Writer`; a sobra de quem está à
  frente fica em `_buf_mic`/`_buf_sys` até o par chegar — é isso que mantém L/R
  em sincronia. Consequências que **não** são acidentes e não devem ser
  "consertadas":
  - o **nome do arquivo sai no `start()`**, então o timestamp do nome é o do *início*
    da gravação (era o do fim) e um crash no meio deixa um MP3 parcial válido. Mas o
    arquivo só aparece no disco no 1º pacote, quando o `_pump` alinha ou desiste
    (~11 s com eco, ~20,7 s sem, medido em 11/11/2026): um crash antes disso não deixa
    MP3 ([armadilha](armadilhas.d/2026-11-12-0034-o-mp3-so-nasce-no-1o-pedaco-de-audio-nao-no-gravar.md));
  - o **ganho por canal deixou de ser retroativo** — vale do momento em que o
    slider é movido em diante (era aplicado ao arquivo inteiro no save, o que é
    impossível quando o áudio já foi encodado);
  - `stop()` **não encoda nada**, só drena e fecha (~450 ms, contra ~11 s para
    20 min de gravação antes — e crescendo linearmente). Encodar no thread de
    captura seria pior que o problema original: a leitura do WASAPI atrasaria e o
    buffer estouraria (áudio perdido).
  - canal que falhou (`_fail`) sai do pareamento (`_mic_live`/`_sys_live`) e
    passa a ser preenchido com silêncio — senão um dispositivo morto trava o
    outro canal para sempre.
- **`RECO_TAG`** ("reco" no nome do arquivo) marca gravações dual-channel; só
  essas recebem diarização/AEC na tela de transcrever. Renomear o arquivo perde a marca.
- **Ganho por canal (mic/sys):** multiplicador linear por canal, ajustável ao vivo
  pelo slider arrastável sobre cada VU meter. Escala **bi-linear** com unity (1,0×)
  no centro: metade esquerda 0×..1× (atenua/muta), metade direita 1×..10× (amplifica);
  arrasto snapa em `GAIN_STEP` (0,5). Aplicado em `MP3Writer.feed`, bloco a bloco
  (ver acima: vale dali em diante, não retroativamente);
  o VU meter reflete o nível já ganhado e o multiplicador aparece
  embaixo da barra (`fmt_gain`, ex. "1,0x"). Persistido em `~/.reco_config.json`
  (`mic_gain`/`sys_gain`). Helpers `gain_to_frac`/`frac_to_gain`/`fmt_gain` e
  constantes `GAIN_MIN/UNITY/MAX/STEP`. Decisão e medições:
  [`roadmap/2026-07-15-ganho-por-canal.md`](../roadmap/2026-07-15-ganho-por-canal.md).
- **Transcrição:** `OVTranscriber`, in-process. Modelo padrão **`large-v3-turbo`**
  e device `AUTO` → **iGPU** (`resolve_device`, ordem `GPU → NPU → CPU`). As duas
  coisas foram **medidas em 29/07/2026**, não escolhidas por intuição — antes eram
  `small` e NPU-first. Segmenta por volume (`vad.segmentar_por_vad`, não janela cega de
  30 s) e agrupa até `ALVO_ACUMULO_S=3.0` de fala. Desde a 0.3.4 o Silero (ONNX pelo
  OpenVINO) **não corta nada**: `vad.ouvir` julga a janela que o Whisper recebeu (no
  microfone, já sem o eco) e (a) tira o trecho que é só enchimento e não tem voz, (b)
  refaz sem contexto a janela com voz que só voltou enchimento, (c) refaz sem contexto a
  janela em laço e, se insistir, o texto ganha `[trecho não transcrito, mm:ss a mm:ss]`.
  Nada disso muda o contexto da janela seguinte. No texto pronto, `antiloop.sem_eco`
  deixa no máximo 2 cópias seguidas de enchimento. Sem o modelo (`assets/vad`), nada é
  julgado, sem aviso na tela. Teste: `python tools/test_vad.py`. Passa contexto via `initial_prompt` (últimas
  ~30 palavras por canal, desligado na NPU). Diarização usa `dominancia_sistema`
  para descartar trechos do mic dominados pelo sistema (eco/interlocutor), com
  `k_db=15` calibrado em `tools/calibrar_dominancia.py` — **⚠️ calibrar só contra
  "só o mic fala" já apagou fala real uma vez** (29/07), sempre confira também a
  população de double-talk (`ambos`) e valide por diff de transcrição real, não
  só por métrica de bloco. Ver [roadmap/2026-07-29-transcricao-precisa-rapida-e-aec.md](../roadmap/2026-07-29-transcricao-precisa-rapida-e-aec.md)
  e [roadmap/2026-07-29-melhoria-transcricao-ao-vivo-vad-diarizacao.md](../roadmap/2026-07-29-melhoria-transcricao-ao-vivo-vad-diarizacao.md).
- **Transcrição ao vivo (`LiveTranscriber`, config `"live"`, default `False`):**
  rascunho durante a gravação, thread própria + `queue.Queue`, alimentada pelo
  `on_pair` do `DualRecorder._pump` (callback só enfileira — nenhum trabalho real
  ali). Segmento fechado (VAD), não janela deslizante — o texto nunca se
  reescreve. Reusa o pipeline já carregado do `OVTranscriber` (nunca uma 2ª
  instância, 828 MB). Ao parar: `LiveTranscriber.stop(wait=True)` **drena a fila
  antes de** disparar a passada final (`_run_live_final_pass` → `_run_transcriber`,
  o mesmo caminho da transcrição manual) — nunca duas chamadas a `pipe.generate`
  no mesmo `WhisperPipeline` ao mesmo tempo. ⚠️ **O teste de estresse de 20 min
  real continua pendente; quem roda é a sessão, não o Gabriel na mão** (memória
  acumulando, cliques na UI e pausa/retomada em prazo longo, com fala tocada
  pelos alto-falantes e cliques por automação de UI) — rodado até aqui só um teste automatizado de
  170s (2m50) com WASAPI real (fala tocada pelos alto-falantes, não MP3
  simulado): duração bateu (erro −0,06s), drain em 0,8s, passada final sem
  conflito. Reduz o risco mas **não substitui** os 20 min; não tratar como
  "pronto pra uso diário" até isso acontecer.
- **Defesa anti-loop (`_degenerado` / `_generate_sem_loop`):** o Whisper trava em
  repetição (caso real: `"o que é"` 147× seguidas). ⚠️ **`no_repeat_ngram_size`
  NÃO resolve — o `WhisperPipeline` o ignora em silêncio**, e o GenAI não expõe
  `compression_factor_threshold`/`logprob_threshold`. A defesa é nossa: detecta
  por compressão zlib (> 2,4) e n-grama repetido (> 3×), refaz com temperatura
  0,2/0,4/0,6 e **descarta a janela** se tudo degenerar. Não substituir por
  parâmetro de config achando que existe um. Desde 16/11/2026 (#31), o `antiloop.sem_eco` (chamado
  no `_merge` e no caminho sem diarização) tira o que a janela sozinha não mostra: a repetição
  **entre** janelas (enchimento curto que o contexto ecoa) e o loop em janela abaixo de 40
  caracteres, fala a fala, como a régua do `paridade.py`. Sai só a cópia além da 3ª seguida; a
  palavra que não é cópia fica. Só tira texto pronto, nunca refaz nem
  mexe no contexto: qualquer mudança no prompt ou no refazer muda todas as janelas seguintes
  (medido: frases reais trocadas e perdidas). Teste sem hardware: `python tools/test_eco_janelas.py`.
  Custo: palavra repetida de verdade 4 vezes ou mais na mesma fala perde as cópias além da 3ª (número
  em dígitos é isento; por extenso, não); em gravação só de mic ou sem diarização a fala é o arquivo
  inteiro. O rascunho ao vivo não passa pelo filtro. Detalhe na armadilha de 16/11/2026.
  **Filtro de escrita (#34, 16/11/2026):** com a língua do Whisper em pt, en ou pl, o `sem_eco` passa antes cada trecho
  pelo `antiloop.na_escrita`: sai a letra que não é latina (ideograma, kana, cirílico, grego…) e a pontuação larga
  (。、), e sai o trecho que fica sem letra nem dígito (inclusive o só de pontuação, como "..."). Letra latina nunca sai
  (`ª`, `º` e `µ` contam como latinas); trecho só de dígitos fica. Tem de rodar **antes** da conta de cópias: depois
  dela, tirar o trecho encosta cópias que ela contou separadas. O `lang` chega pelo `_merge(me, them, lang)` e pelo
  `texto_corrido(segs, lang)`; sem língua, ou outra língua (`transcrever.py --lang ja`), não há filtro. Não resolve
  o enchimento em português que sobra em trincas. Teste: `python tools/test_escrita.py`.
- **Modelo pedido sem match não cai em silêncio no bundlado (12/08/2026):**
  `_find_model_dir(size)` devolve `None` (não mais o primeiro modelo válido)
  quando o `size` pedido não existe no disco — `ensure_ov_model` baixa de
  verdade nesse caso; só usa o modelo bundlado (`small`) como fallback se o
  download falhar (offline), com status explícito. Antes, máquina nova
  transcrevia para sempre com `small` achando que usava `large-v3-turbo`.
- **Exclusão de gravação vai pra Lixeira (12/08/2026):** `_excluir_gravacao()`
  usa `SHFileOperationW` com `FOF_ALLOWUNDO` (ctypes, sem dependência nova);
  fallback `unlink()` fora do Windows ou se o shell recusar.
- **Instância única (12/08/2026):** mutex `Local\Reco.SingleInstance`
  (`CreateMutexW`) no `__main__`; uma 2ª instância detecta
  `ERROR_ALREADY_EXISTS`, manda a mensagem registrada `Reco.Show` pro
  `HWND_BROADCAST` e sai — `tray._wnd_proc` trata isso como um clique no
  ícone (mostra/ativa a janela da 1ª). `--selftest`/`--transcribe` saem antes
  desse ponto e nunca criam o mutex.
- **Cancelamento de eco (`cancel_echo`):** mínimos quadrados em blocos de 2 s com
  6 taps + pós-supressão residual. Roda **só na transcrição** (canal do mic, com
  o R como referência) — o MP3 é gravado cru, de propósito (limpeza é exportação
  sob demanda, não gravação).
  Números honestos, medidos em 19/08/2026 com `tools/medir_aec.py` em três
  gravações: **ERLE mediano +15,5 / +6,4 / +9,0 dB, com dano na voz do usuário
  ≤ +1,2 dB** (decomposição: +8,7 dB de cancelamento linear, +6,8 dB de
  pós-supressão). O "~7 dB" que estava escrito aqui vinha de uma medição com
  métrica inválida.
  ⚠️ **Duas regras que passam a valer, e a segunda custou uma auditoria inteira:**
  (1) **ERLE sozinho é métrica proibida** — reportar sempre o par (ERLE, dano na
  voz); (2) **rotular far-end/near-end exige o canal do sistema ALINHADO.** Os
  canais saem 200 a 400 ms desalinhados (latência de buffer, sinal variável), e
  rotular por energia simultânea troca eco por voz: nessa métrica o AEC "aparecia"
  destruindo 28 dB da voz do Gabriel, e o diagnóstico que saiu disso está
  registrado como erro em [ARMADILHAS.md](ARMADILHAS.md). Use `tools/medir_aec.py` (rotula
  alinhado, é o gate de regressão); `tools/medir_eco.py` **não** serve para julgar
  AEC. Contexto completo:
  [roadmap/2026-08-19-melhoria-antieco-de-verdade.md](../roadmap/2026-08-19-melhoria-antieco-de-verdade.md)
  — inclui o acoplamento real (77–93% da energia do mic, medido por regressão com
  controle negativo) e o teto out-of-sample (~2,5 dB: o mic do Intel Smart Sound
  aplica AGC própria e o caminho de eco muda com o conteúdo). A deriva de clock
  (−65,8 ppm em 23/07, +21 ppm em 19/08) é um dos tetos, não o único.
  ⚠️ **Duas ressalvas medidas em 30/08/2026** (detalhe em [ARMADILHAS.md](ARMADILHAS.md) e
  [roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md](../roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md)
  § 4.10–4.13): (1) os números acima são de **janela contígua**, e o pipeline roda
  o AEC sobre partes de grupo VAD **concatenadas** — regime diferente, ainda não
  medido; (2) a rede de segurança do `cancel_echo` compara **RMS global** e por
  isso não pega o caso em que o filtro soma energia (ERLE ≤ 0 em 2 de 13
  gravações, ambas com salto de alinhamento).
  **Desde 16/11/2026 (#21, E4b) há uma segunda rede, por quadro** (`aec_guarda.sem_piora`,
  chamada logo antes do `istft`): o quadro da STFT cuja saída, já com a pós-supressão,
  tem mais energia que a entrada volta a ser o do mic. Não é por bloco de 2 s, como o
  roadmap desenhou: o mínimo quadrado tem `h = 0` como candidato, então o bloco inteiro
  nunca piora e a régua por bloco não dispara. Em sinal sintético
  (`tools/test_aec_guarda.py`): acoplamento de −36 dB vai de ERLE −15,5 a −7,3 dB (a
  50 ms ou mais da voz, de −14,8 a 0,0), casos sãos sem regressão, dano igual. Na fala dupla
  o que se mede é o eco que volta sob a voz (o voz/resto não discrimina: com o AEC desligado ele passa); a
  −30 dB ou menos (tolerância posta depois de ver os números) a diferença com/sem régua troca de sinal entre
  sementes, então lá o teste não prova custo nem ausência de custo. **Em
  gravação real ainda não medido** (`tools/medir_aec.py` no arquivo de 21/08 15:00 e
  `tools/varrer_aec.py` nos 13 da § 8.5). A rede global de 1,05 continua.

## Biblioteca de gravações e resumo IA (12/08/2026)

- A view **"Gravações…"** lista a pasta de saída (duração via PyAV, cache por
  `(path, mtime)`), com busca por nome E por conteúdo dos `.txt` e ações
  reproduzir/transcrever/abrir transcrição/resumo IA/excluir (excluir =
  Lixeira; o `.txt`/`.resumo.md` ficam — o transcript sobrevive ao áudio).
  Desde 13/08/2026 as 5 são ícones **Lucide** vetoriais (`_icon()`,
  [roadmap/2026-08-12-icones-lucide.md](../roadmap/2026-08-12-icones-lucide.md)).
  O ✓ da coluna "tem .txt" do `Treeview` continua texto — limitação do
  widget (`ttk.Treeview` só aceita imagem na coluna `#0`; célula de coluna
  comum é texto), não escolha de escopo. **O filesystem é o banco** (mp3 +
  .txt + .resumo.md lado a lado) — sem SQLite, de propósito.
- ⚠️ **A biblioteca lê só `x.txt`; o `tools/transcrever.py` escrevia `x.mp3.txt`**
  — 43 `.mp3.txt` antigos (texto corrido) são invisíveis para a view (sem ✓, fora da
  busca por conteúdo). Desde 11/11/2026 o script grava gravação do Reco em `x.txt`,
  diarizada como o app; os antigos ficam no disco até serem retranscritos. Ler as duas
  convenções continua sendo o conserto do leitor (E3a): [ARMADILHAS.md](ARMADILHAS.md) §
  "A biblioteca não enxerga as transcrições do `tools/transcrever.py`" e §
  "`transcrever.py` sem flag gravava texto corrido".
- ⚠️ **Áudio corrigido não apaga texto velho:** existindo `x_alinhado.mp3`, ele é a
  fonte canônica da transcrição do par; o `.txt` do original sobrevive, só deixa de
  ser o mostrado. Regra completa em
  [roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md](../roadmap/2026-08-21-salto-de-alinhamento-sob-carga.md) § 6.6.
  **No app novo desde 16/11/2026 (#21, E3b)**, no motor (`library.par_alinhado`): a linha
  do original traz `alinhado`, o `txt` e a busca vêm do texto do alinhado (se ele ainda
  não tem texto, do próprio), o resumo lê esse texto e o `transcribe.file` do original
  transcreve o alinhado e grava `x_alinhado.txt` (`fonte` na resposta). Os dois seguem na
  lista. O Tk de reserva não mudou (o `reco.py` não cresce); a marca visual na linha
  ficou para depois. Sem o E1 (o `alinhar_gravacao.py --aplicar` recusar quando não dá
  para alinhar), um `_alinhado.mp3` ruim vira a fonte sozinho (§ 6.6, "o que reverteria").
- **✦ Resumo IA**: roda `claude -p --model sonnet` (CLI do Claude Code do
  usuário, via `shutil.which`) com a transcrição no stdin e salva
  `<gravação>.resumo.md`; se já existe, abre (refazer = excluir o .md). Sem
  CLI → status claro; o app segue 100% funcional sem ele. Prompt em
  `PROMPT_RESUMO`; opt-in por clique, nunca automático (consome a assinatura
  do usuário). ⚠️ **O `--model sonnet` é cravado de propósito**: sem a flag, o
  `-p` herda o default da máquina — que aqui era Fable 5 (1M) em effort
  xhigh, o tier mais caro possível, para um resumo de reunião. Trocar o
  modelo = editar a flag em `_lib_resumo`, nunca removê-la.
- Origem, análise de mercado (Meetily/Char/anarlog/OGAD) e os NÃO-fazer
  (tela no Windows, LLM embarcado, SQLite, notepad):
  [roadmap/2026-08-12-melhoria-biblioteca-e-resumo.md](../roadmap/2026-08-12-melhoria-biblioteca-e-resumo.md).

## Ícones Lucide (13/08/2026)

15 dos botões que eram emoji de texto (mistura `Segoe UI Symbol`/`Segoe UI
Emoji` inconsistente entre si) agora são ícones **Lucide** vetoriais, tingidos
com a cor do tema em runtime — os 13 do roadmap original mais `abrir_transcricao`
(📄, `file-text`) e `resumo_ia` (✦, `sparkles`), fechados no mesmo dia numa
segunda passada. Três camadas — decisão e trade-offs completos em
[roadmap/2026-08-12-icones-lucide.md](../roadmap/2026-08-12-icones-lucide.md):

1. `assets/icons_src/*.svg` — fonte Lucide baixada (dev-time, versionada, NÃO
   entra no bundle).
2. `tools/gerar_icones.py` — rasteriza cada SVG numa máscara PNG
   branco-sobre-transparente em `assets/icons/*.png` (essas sim entram no
   `.exe`, `reco.spec` `datas`). Rodar de novo só se trocar/adicionar ícone.
3. `App._icon(nome, cor, tamanho)` (runtime) — abre a máscara com Pillow,
   recolore via `putalpha`, cacheia em `self._icon_cache` por
   `(nome, cor, tamanho)`. Troca de tema/`_rebuild_ui` só pede a cor nova; o
   cache velho fica órfão e não atrapalha.

⚠️ **Fallback nunca escondido em `_icon()`.** Se a máscara ou o Pillow faltar,
`_icon()` devolve `None` e quem chamou decide — `_btn`/`_link` só setam
`image=` quando `_icon()` teve sucesso, então o `text=` (emoji/palavra antigos)
sempre passado pelo caller aparece sozinho. **Nunca** passar `text=""` num
botão ícone-só sem essa rede: viraria botão em branco silencioso se o Pillow
faltar no bundle (era exatamente esse bug que o `reco.spec` excluindo `'PIL'`
de propósito ia reintroduzir — corrigido junto: `'PIL'` saiu dos `excludes`,
entrou em `hiddenimports` com `PIL._tkinter_finder`).

⚠️ **`compound` decide se o ícone substitui ou acompanha o texto.** Default de
`_btn`/`_link` é `compound="none"` (Tk: só a imagem aparece se ela existir,
senão o texto) — é o que faz o fallback funcionar. Botão com ícone **e**
palavra visíveis ao mesmo tempo (ex. "Gravar", "Transcrever") precisa passar
`compound="left"` explicitamente na chamada — sem isso o ícone esconde o
texto por padrão.

O "✓" de célula da coluna "tem .txt" do Treeview da biblioteca continua
texto — não é escolha de escopo, é limitação do widget: `ttk.Treeview` só
aceita `image=` na coluna `#0` (a árvore em si), célula de coluna comum é
texto e ponto. O cabeçalho dessa mesma coluna ("📄") também ficou como
glifo — `Treeview.heading()` aceita `image=`, mas trocar só o cabeçalho
sem poder trocar as células abaixo dele criava uma mistura pior que a
consistente hoje.

## Cohere Nano e a reserva Whisper (0.3.5)

`nano.py`. Opções → «Modelo»: `transcritor` = `whisper` (padrão) ou `nano`; `model` segue sendo o tamanho do
Whisper. O Nano recebe **a mesma janela** que o Whisper (`vad.ouvir`, microfone já sem eco): janelas, horários
e quem fala não mudam; acima de 35 s a janela é partida no ponto mais quieto.

- **Trecho que o Nano não entende** (vazio com voz firme, erro ou laço), em duas formas
  (`nano.RESERVA_NAS_JANELAS`, **desligada** desde 01/01: um modelo só):
  - ligada: o Whisper `large-v3-turbo` ouve só aquele trecho, sem contexto, carregado na hora e solto no fim do
    lote ou da gravação (`nano.soltar`); o log conta o que ele devolveu, sem o texto;
    Saiu porque, nos 14 trechos da régua, o Whisper não recuperou frase da conversa e trouxe enchimento e islandês;
  - desligada (o padrão): o trecho sai marcado como não transcrito (vazio só com `MARCA_MIN_FIRMES` quadros de voz
    firme, para um «sim» solto não virar marca).
  - Vazio com menos de `vad.MIN_FIRMES` quadros firmes não vai a lugar nenhum: nas janelas de sobra de eco o
    Whisper escreve islandês (gravação de 18/08).
  - Sem o Nano (1ª vez sem internet, falha ao carregar), o Whisper ouve tudo, com aviso.
  - Pedaço perdido no meio de uma janela partida ganha a marca no horário dele, não some.
- **Modelo:** ONNX int8 com revisão e SHA256 fixados, baixado na 1ª vez para `models/cohere-transcribe-2-nano-int8`
  (~490 MB). Só o filtro de áudio (`assets/nano/mel128.npz`) vai no instalador.
- **Onde roda:** no processador, pelo `onnxruntime` (fixo em 1.32.0); «Processar em» só vale para o Whisper. Com a 1.32.0
  os 284 trechos da régua saem iguais aos do `onnx-asr`; com a 1.27.0, 31 saíam diferentes, e pelo OpenVINO, que já ia
  no app, 36 (e a memória ia a ~5,7 GB contra ~1 GB; na placa Intel o modelo não abre). **Trocar a versão muda o texto:
  rode `tools/comparar_nano.py` antes.**
- **`--transcribe` (linha de comando) segue o Whisper** mesmo com o Nano escolhido: automações contam com o texto dele.
- **«Modo de baixo uso»** (`baixo_uso`, desmarcado): o Nano usa `nano.NUCLEOS_BAIXO_USO` núcleos; no Whisper não
  muda nada. Baixar a prioridade do processo saiu em 01/01: com o processador cheio atrasava a captura em até 7 s.
- **Laço do Nano:** além do `_degenerado`, `nano.repete` (oração de 4+ palavras 3 vezes seguidas), escrita depois de
  ver o caso de 10/08; nos 284 pedaços da régua só pegava laços. Com 3 palavras não conta:
  é fala comum, e a marca apaga o trecho inteiro.
- **Erro do Nano num trecho** vai ao Whisper mesmo com a reserva desligada (com menos de `vad.MIN_FIRMES` quadros de
  voz, nada). Se o Whisper também não abrir, a transcrição falha: assim o áudio não é excluído.
- Provas: `tools/test_nano.py` (sem modelo) e `tools/comparar_nano.py` (mesmo texto que o `onnx-asr`).

## Config e persistência

`~/.reco_config.json` via `load_config`/`save_config` (escrita atômica). Defaults
em `_CFG_DEFAULTS`. Ao adicionar uma opção nova, incluir o default lá.

⚠️ **Mudar um default NÃO alcança quem já usou o app.** `load_config()` deixa o
arquivo salvo sobrescrever os defaults — o que é correto (a escolha do usuário
tem de ganhar), mas significa que trocar `_CFG_DEFAULTS` é inócuo para qualquer
config existente. Se a mudança **precisa** chegar aos usuários atuais, suba
`CFG_MIGRACAO` e trate o caso em `_migra_config()`: ela roda uma vez (marcada em
`_migracao` dentro do próprio JSON) e só promove valores que eram o **default
antigo**, preservando escolha deliberada. Foi assim que `small` → `large-v3-turbo`
e `NPU` → `AUTO` chegaram na máquina do Gabriel em 29/07/2026.

**Migração 2 (11/10/2026) é a exceção: incondicional.** `mic_device`/`sys_device` viram
`"auto:console"` em qualquer config existente, porque o combo gravava no JSON o
dispositivo que o próprio app pré-selecionava (escrita programática disparava o
`trace_add`): nada no arquivo distingue escolha deliberada de autosave. Quem tinha
escolha manual refaz com 1 clique.

### Dispositivo: valor no config e Auto

`mic_device`/`sys_device` guardam `"auto:console"` (padrão do Windows, papel
`eConsole`), `"auto:comm"` (padrão de comunicação, `eCommunications`) ou um id de endpoint
(escolha manual). **O config é a única fonte da verdade**: o combo só mostra, e só o
`<<ComboboxSelected>>` grava (`_on_device_selected`, por índice). ⚠️ Nunca voltar a
`trace_add("write")` nem a ler o combo para decidir o dispositivo.

- `resolve_audio_device(valor, kind)` → `(id, nome, via)` com enumeração fresca
  (⚠️ **não** `resolve_device`: esse nome é do acelerador OpenVINO, e uma 2ª `def` de mesmo
  nome sobrescreve a 1ª sem erro de import; o guard confere def duplicada); `via` =
  `auto` | `manual` | `ausente`. Id salvo que sumiu (fone desligado) cai no padrão do
  console com aviso no status e **nunca devolve id morto** (o recorder preencheria o
  canal com zeros: o silêncio sem alarme do PDI de 29/09).
- `default_endpoint_id(kind, role)` chama `GetDefaultAudioEndpoint` pela API privada do
  `soundcard` (`mediafoundation._DeviceEnumerator`/`_ffi`/`_com`; o pacote só expõe o
  papel 0): por isso o pin `soundcard==0.4.6`. Papel 2 que falhe cai no 0.
- No **clique de Gravar** roda síncrono `resolve_audio_device` (mic + sistema) **e** um
  `scan_device_state` (atualiza os rótulos Auto com o nome de agora): exceção declarada a
  "COM fora do Tk", porque o id tem de existir antes do `DualRecorder.start`. Medido por
  `tools/test_dispositivo_auto.py`: ~4 ms + ~6 ms nesta máquina (28 ms numa medição
  fria). O scan do botão "Atualizar dispositivos" roda fora do Tk.
- `auto:comm` cuja chamada de API privada falhe cai no console só com um `print` no
  console de debug (a UI mostra o rótulo "comunicação" e grava o console).
- `import reco` roda `load_config()` (para o idioma) mas **não grava**: a migração só é
  persistida por `load_config(persist=True)`, que é só o `App.__init__`. Persistir antes
  de o exe novo existir faz o exe antigo regravar o id do padrão (ver ARMADILHAS,
  "Migração de config persistida antes do exe novo").

## Contrato de tela da interface nova (11/11/2026)

A interface nova (Tauri, Fase 3 do [roadmap Reco em Rust](../roadmap/2026-11-11-melhoria-reco-em-rust.md))
segue [design/DESIGN.md](../design/DESIGN.md): janela fixa, área com altura reservada, nada se move no
clique (regras R1–R15), skin Fita por padrão e Caderno e Instrumento em Opções › Visual. As regras moram só
lá; aqui fica o porquê: a janela Tk pula a cada clique
([armadilha](armadilhas.d/2026-11-12-0037-janela-sem-tamanho-fixo-pula-a-cada-clique-tk-e-webview.md)).
Prova: `node design/testar-anti-pulo.cjs` e `node design/testar-contrato.cjs` saem com 0 (com `--sabotar`,
com 1); a Fase 3 roda os mesmos testes contra a interface real com `--url`.

## Motor (`engine/`) (11/11/2026)

Motor sem janela que a interface nova (Tauri, Fase 3 do
[roadmap Reco em Rust](../roadmap/2026-11-11-melhoria-reco-em-rust.md)) comanda (§ Casco, abaixo). Contrato
completo (comandos, eventos, códigos, timeouts, CLIs): [PROTOCOL.md](PROTOCOL.md). O app Tk segue
sendo o que se usa; nada do motor entra no `Reco.exe`.

- **Servidor** (`engine/reco_engine/server.py`): JSON Lines por stdin/stdout, uma thread lê o stdin,
  uma thread por pedido, lock na escrita (F2-D1). O stdout é isolado no descritor (o canal é um
  `os.dup(1)`; o fd 1 vira o stderr) e o pipe do stdin sai do fd 0, que vira NUL: com a leitora
  presa no `readline`, carregar DLL em outra thread travava até a próxima linha (ARMADILHAS).
- **`import reco` sem mudar uma linha**, em segundo plano (`boot.py`): o `hello` responde antes
  (F2-D3), o evento `ready` sai quando o import termina, e um aquecimento importa `scipy.signal`,
  `av`, `openvino`, `openvino_genai` (nunca o `WhisperPipeline`, F2-D4). A thread do import **nunca
  termina**: é a dona do COM do `soundcard` (sem ela, enumerar dispositivos volta vazio).
- **Orquestração reimplementada** (os métodos do `App` não são importáveis): `recording.py`
  (`_start_rec`, `_stop_rec`, pausa, erro de canal, `_quit`), `conclude.py` (Salvar/Excluir/Transcrever,
  passada final do ao vivo, modo nota), `transcribe.py` (`_run_transcriber`, `_autosave_txt`),
  `library.py`, `extras.py`, `modelo.py` (`model.update_check`: a consulta ao hub, com prazo de 15 s, e o
  download da revisão nova não ocupam a vaga da transcrição; só a troca de pasta, com o motor ocioso), `cli.py`.
  Estado comum em `core.py`.
- **Transcritor único** por processo (`make_transcriber()` uma vez), compartilhado com o ao vivo e as
  passadas finais; um `pipe.generate` por vez (`busy`).
- **O motor é o dono do config** (D6): `config.set` relê o arquivo cru, faz merge, aceita só chaves de
  `_CFG_DEFAULTS` ou `casco_*`, grava e relê; nunca `load_config(persist=True)`. O casco nunca grava
  `~/.reco_config.json`.
- **D11**: EOF no stdin ou `shutdown` no meio da gravação fecham o MP3 (header com a duração) antes do
  `os._exit`.
- **Biblioteca** acha `x.txt` e, se faltar, `x.mp3.txt` (o app só a primeira).
- **Build do motor**: `python engine/build.py` (PyInstaller onedir, `engine/reco-engine.spec`) sai em
  `engine/dist/reco-engine/` e `engine/build/` (fora do git, e longe do `dist/Reco` do app aberto);
  `--smoke` mede spawn → `hello`/`ready` e **sai com 1** se o `ready` vier com `error` (o `hello` responde
  antes do `import reco`: um congelamento sem um import oculto diz `hello ok` e responde `unavailable` a tudo)
  ou se o `devices.list` falhar; `--motor <cmd…>` roda o mesmo julgamento contra outro processo. Sem pyarrow e duckdb, sem o modelo `small`, com `tkinter` e
  `PIL` (o `reco.py` os importa sem guarda), `console=True` escondido pelo `CREATE_NO_WINDOW` de quem
  sobe.
- **Teste**: `python tools/test_engine_protocol.py` (rodada padrão sem gravar; flags em
  [TOOLS.md](TOOLS.md)). Rodar antes de commitar mudança no motor.

## Casco Tauri e interface nova (`app/`) (12/11/2026)

App novo da Fase 3 do [roadmap Reco em Rust](../roadmap/2026-11-11-melhoria-reco-em-rust.md), o de uso desde
12/11/2026 (instalador `Reco_0.3.0`; o `Reco.exe` Tk fica de reserva até a Fase 4 fechar). O instalador de teste 0.1.0
se chamava "Reco Novo": quem o tem desinstala antes. Três camadas, cada uma com um dono:

| camada | onde | é dona de |
| --- | --- | --- |
| interface | `app/ui` (TypeScript + Vite, sem framework) | o desenho: a tela é projeção de uma `Vista` |
| casco | `app/src-tauri` (Rust, Tauri 2) | janela, bandeja, hover, instância única, atalho, notificações, ciclo de vida do motor |
| motor | `engine/` (Python congelado, § Motor) | gravar, transcrever, config, biblioteca |

- **Protocolo**: JSON Lines por stdin/stdout ([PROTOCOL.md](PROTOCOL.md)). A interface fala com o motor só
  pelo comando `engine_request` do casco (`shutdown` reservado a ele); eventos chegam como `engine-event`, e
  `engine-status` diz quando o motor sobe ou cai. O casco nunca grava `~/.reco_config.json` (D6): as
  preferências dele são chaves `casco_*` gravadas pelo motor.
- **Módulos do casco** (`app/src-tauri/src`): `motor/` (Router por id, processo com reinício e backoff, log com
  rotação, prazos por comando, `saida.rs` do Sair seguro), `comandos/` (motor, arquivos, janela), `estado.rs`
  (reações puras aos eventos), `bandeja.rs`, `hover.rs`, `instancia.rs`, `atalho.rs`, `autostart.rs`, `avisos.rs`.
- **Iniciar com o Windows** (`autostart.rs`, desde 12/11/2026): grava à mão `HKCU\…\CurrentVersion\Run` /v `Reco` =
  `"<exe>" --oculto`, **com aspas**, e desligar apaga também a marca em `…\Explorer\StartupApproved\Run`. Não voltar
  ao `tauri-plugin-autostart`: o `auto-launch` dele grava o caminho sem aspas (a pasta do usuário pode ter espaço) e
  deixa a marca ao desligar. Na partida, só o valor antigo sem aspas **deste mesmo exe** é regravado com aspas; outro
  caminho fica como está (um casco de build em `C:\pt` não toma o boot do instalado) e desligado não cria nada.
  Os testes usam `HKCU\Software\RecoTeste`, nunca o `Run` real.
- **Quem encadeia o parar** (F3-D13): `parar_gravacao` pede `rec.stop` e, com `auto` (nota ou passada final),
  o `rec.conclude` em segundo plano; o resultado vai à tela pelo evento `reco-conclusao`. Tela e bandeja param
  pelo mesmo caminho. A ordem entre esse evento e a resposta do `parar_gravacao` não é garantida: a tela guarda
  a conclusão que chega antes.
- **Contrato de falha (D11)**: Sair gravando pede `rec.stop` e espera a resposta (até 120 s) antes do
  `shutdown`; com o arquivo em `stopping` (Parar seguido de Sair), espera o `state` sair dele, sem `rec.stop`
  novo. Motor caído com arquivo aberto (`recording`, `paused`, `starting`, `stopping`) → ícone em idle,
  notificação e o alarme "A gravação foi interrompida" na tela, que nunca segue "gravando"; motor caído ocioso
  → aviso "motor fora do ar" com Gravar desabilitado até ele voltar. O reinício nunca religa a gravação.
- **Instância única**: o mesmo mutex `Local\Reco.SingleInstance` do app velho, por Win32 próprio (F3-D2),
  e a mensagem `Reco.Show` nos dois sentidos. O exe do casco com `--transcribe …` repassa ao motor antes do mutex (D6, F3-D14).
- **Interface** (`app/ui/src`): a estrutura nasce uma vez no `index.html` (áreas `data-area` do DESIGN.md) e
  `render/*.ts` só troca texto, atributo e variável CSS (nada de refazer a árvore, VU sem criar nó);
  `controle/*.ts` leva eventos e cliques à `Vista`. O botão principal ignora o 2º clique do duplo clique, o
  aperto que começou antes de ele trocar de papel e outro clique com um pedido curto em voo. Skin e tema saem
  de um cache local antes do primeiro desenho e se reconciliam com o config do motor.
- **Anti-pulo**: a interface real passa nos testes da Fase 1 com `--url` (`design/testar-anti-pulo.cjs` e
  `testar-contrato.cjs`, contra o `ui:preview` na porta 1431, com o backend falso `mock.ts` e o condutor de
  estados `window.vitrine`).
- **Provas**: `cargo test --manifest-path app/src-tauri/Cargo.toml -- --include-ignored` (os ignorados sobem
  um motor falso em Python), `npm --prefix app run i18n:check`, `node app/ui/tests/{gravar,telas,revisao,passo17,paridade}.cjs`,
  `python tools/test_nsis_atalho.py` (hooks do instalador: `/S` sem atalho na Área de Trabalho). O Playwright não
  está no `app/package.json`: os `.cjs` o acham por `PLAYWRIGHT_CORE`, `playwright-core`, `playwright` ou o global de
  `npm root -g` (`npm i -g playwright` e `npx playwright install chromium`); o `--include-ignored` pede `python` no
  PATH, e o `motor_real_hello`, Python com o `requirements.txt`. O backend falso
  manda o que o motor manda (ex.: `console`/`comm` do `devices.list` são nomes, não ids): forma divergente deixa a
  tela quebrada no app e verde nos testes (defeito 2 do passo 17).
- **Pronto para gravar**: o README diz "menos de 1 s". Medido: mediana 0,773 s de três aberturas a quente do
  instalador `96B45826` com a CPU abaixo de 30%, contra 1,515 s do app Tk (Fase 0, máquina livre); com a CPU a 79–85%
  por outras sessões deu 1,986 s ([relatório da Fase 4](../roadmap/2026-11-11-melhoria-reco-em-rust.d/fase-4-relatorio.md),
  passo 14). Builds completos levaram de 342 a 656 s (uma vez 1435 s) na máquina de desenvolvimento.
- **Build**: `powershell -ExecutionPolicy Bypass -File app/build.ps1` congela o motor, roda o smoke (que
  reprova `ready` com erro), `npm ci`, a interface e o `tauri build` (NSIS). O instalador fica em
  `<CARGO_TARGET_DIR>\release\bundle\nsis` (nesta máquina `C:\pt`), fora do repo; o script nunca abre o app.
