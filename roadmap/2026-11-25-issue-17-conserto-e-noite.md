# #17 do Reco: terminar o conserto do som perdido sob carga (sem som) e rodar a noite de prova às 04h

Pedido despachado pela dev-2f (conversa c38e9592) em 25/11/2026 ~00h15. Projeto: Reco (`C:\Dev\reco`). Antes de
editar, leia o hub `C:\Dev\cerebro\projetos\reco.md`, o `CLAUDE.md` do Reco e `docs/ARMADILHAS.md` (é gerada:
entrada nova por `python tools/visoes.py novo`).

## Contexto (para quem nunca viu a conversa)

- **O defeito (dosxnjos/reco#17):** com o PC pesado, a gravação perde pedaços de áudio, os canais (L = microfone,
  R = som do PC) desalinham e o Parar demora ou perde a gravação.
- **O conserto em curso** mora no ramo local `wt/issues-17-21-22-34`, na cópia
  `C:\Dev\reco\.claude\worktrees\issues-reco` (HEAD `9747248` mais o commit deste pedido). Ele é feito de três
  partes, todas em `captura.py`:
  - A1/A1b: leitura com buffer de 1 s e dreno no Parar;
  - A2: `Relogio`, que prende a contagem de cada canal ao horário QPC de cada pacote do WASAPI;
  - a trava do MP3, que já saiu na 0.3.1.
- **O plano inteiro** é o roadmap `roadmap/2026-11-16-issues-17-21-22-34.md` desta cópia. Leia pelo menos:
  - o passo 3: a regra de leitura F5-D9 e os adendos 1 e 2;
  - a seção «Noite de 17/11», com o adendo 3;
  - a seção «Resultado (18/11, 03:05 a 04:15)», com as linhas cruas, a leitura e o «O que falta».
- **A noite de 18/11 reprovou** pela regra:
  - adendo 3: sob a carga `gil`, o canal do sistema recebeu 43 a 122 s de zeros completados em 180 s e terminou
    4 a 6 s curto; uma `cpu` teve 3 s de zeros nos dois canais;
  - carga parada: o déficit ficou em 145 a 180 ms, contra o limite de < 30;
  - o controle `--sem-dreno` não apareceu;
  - o D1 ficou inconclusivo.
  
  Com a CPU ocupada, o depois saiu limpo, e nenhuma das 30 corridas perdeu a gravação.
- **Os scripts da noite** foram apagados do scratchpad pela limpeza de disco de 23/11 e foram recriados em
  `tools/noite17/` desta cópia:
  - `gera_sinal.py`: o mesmo sinal sintético, semente 23;
  - `diag_relogio.py`: imprime `RELOGIO <canal> emitidos_s inventados_s cortados_s`;
  - `noite.sh`: o mesmo roteiro de corridas, com a pasta de trabalho e o horário-limite por argumento.

## O que o Gabriel autorizou (25/11 ~00h10, nesta forma)

«Bom, por mim pode terminar os testes aí pra gente garantir tudo, só que vai ter que ser feito umas 4 da madrugada.
Só essa questão de teste com Bluetooth não vai rolar por agora.»

Isso vale como o «pode tocar» para **uma** noite de teste com som sintético, começando por volta das **04h**. Não
cobre publicar nem instalar versão nova: se passar, pede-se o «pode» dele pelo `contigo.md`. A #11 (fone
Bluetooth) fica de fora.

## Parte A: conserto, sem som (antes da noite)

Faça na cópia `issues-reco`, com commit por pathspec no ramo `wt/issues-17-21-22-34`. Nada de push nem PR.

1. **Separar no `Relogio` os dois contadores:** zeros de buraco real (no `_acertar`, salto do QPC entre pacotes)
   e zeros inventados depois de `SILENCIO_S` sem pacote (no `_inventar`). Expor os dois no `diag_relogio.py`. Prova
   em `tools/test_captura.py`.
2. **Achar a causa do canal do sistema sob `gil`**, sem som, por simulação ou pelos contadores de descontinuidade
   do WASAPI, e consertar. As candidatas:
   - o leitor preso no GIL por mais que o buffer do loopback e o WASAPI descartando;
   - o `Relogio` completando onde não devia;
   - o canal curto no Parar.
   
   Remédios possíveis: buffer maior no loopback, leitor que segura menos o GIL, ou o que a medição mostrar. O
   leitor em Rust da Fase 5 é grande demais para este pedido: se for o único caminho, registre e pare antes da
   noite.
3. **Carga parada:** o déficit de −145 a −180 ms com dreno e o `--sem-dreno` abaixo de 200 ms. Explique sem som o
   que esses números medem. Mudar a régua só por **adendo datado e commitado antes da noite**, com o motivo medido.
   Nunca afrouxe um limite para passar: se o motivo for «o número não bate», a régua fica como está.
4. **Provas obrigatórias, com home falsa e `~/.reco_config.json` intacto:**
   - `tools/test_captura.py` → `falhas 0`;
   - `tools/test_encoder.py`;
   - `tools/test_alinhamento.py`;
   - `tools/test_engine_protocol.py`;
   - `ruff`;
   - a trava de tamanho do `reco.py`: ele não cresce contra o HEAD, e código novo vai para um módulo irmão listado
     nos `hiddenimports` dos dois specs.
5. **Revisão adversarial** por subagente sem contexto (por exemplo o `revisor-diff`) antes de dar a Parte A por
   pronta.

## Parte B: a noite de prova, com som sintético, às 04h

1. **Quando:** às 04h00 da primeira madrugada em que a Parte A estiver pronta e provada até as 03h30. Se não ficar
   pronta a tempo, vale a madrugada seguinte, no mesmo horário. Nenhuma corrida começa depois das **05h40**
   (`noite.sh ... 0540`). Agende com `CronCreate` nesta aba. O cron só vive com a aba aberta, então não feche a aba
   até a noite acabar.
2. **Preparação, antes da hora:** numa pasta de trabalho (o scratchpad desta aba):
   - `base/` = `git archive` do `origin/master` do Reco (hoje `5930520`, com a 0.3.2), com o commit em `base.commit`;
   - `dep/` = `git archive` do topo do ramo, com o commit em `dep.commit`;
   - `diag_relogio.py` copiado para lá;
   - o sinal gerado por `python -I tools/noite17/gera_sinal.py <pasta>/sinal-denso.wav`.
   
   O git deste PC converte LF em CRLF: se o `bash` reclamar de `$'\r'`, rode uma cópia sem CR
   (`tr -d '\r' < tools/noite17/noite.sh > <pasta>/noite.sh`). Base e depois usam a mesma ferramenta e o mesmo sinal. Se o ramo mudou `tools/test_gravacao_sob_carga.py`, copie
   a do ramo para dentro de `base/tools/`, como nas noites anteriores.
3. **Na hora:**
   1. Confira a hora, a memória livre e que nenhum arquivo de `~/Documents/Reco` mudou nos últimos 5 min (só a
      data; **nunca** abrir, copiar ou ler nada dali).
   2. Avise por `SendMessage` a dev-0d e a dev-9c (o Gabriel pediu as duas) de que vem carga pesada e som até no
      máximo 06h. Se elas não estiverem no `ListAgents`, avise as sessões que aparecem como `busy`.
   3. Rode a fumaça: `bash tools/noite17/noite.sh <pasta> sinal <pasta>/sinal-denso.wav 0540`. Ela tem de sair com
      `RELOGIO` nos dois canais e com `emitidos_s` a ±2% de 60.
   4. Rode as rodadas: `bash tools/noite17/noite.sh <pasta> rodadas <pasta>/sinal-denso.wav 0540` em segundo plano,
      com um `Monitor` com prazo (`timeout` antes do `tail -F`; rearmar a cada 30 min).
   5. No fim, avise as mesmas sessões e confira que não sobrou processo de carga.
4. **Leitura:** pela regra F5-D9, os adendos 1 a 3 e o adendo novo da Parte A, se houver, sem mudar nada depois de
   ver número. As linhas cruas vão para uma seção nova «Resultado (data)» no roadmap `2026-11-16-...`, no formato
   das noites anteriores. Commit por pathspec.
5. **Se passar:** gere o instalador 0.3.3 com A1+A1b+A2 só se o Gabriel disser «pode lançar» ou «pode instalar».
   Até lá, escreva no `contigo.md` uma linha leiga pedindo esse «pode». **Se não passar:** fica no ramo, e o relato
   diz o que falta.

## O que NÃO fazer

- Tocar gravação do Gabriel, ou qualquer som que não seja sintético; abrir, ler ou copiar `~/Documents/Reco`; mexer
  no `~/.reco_config.json` real; instalar ou abrir o app sem checar que ele não está gravando.
- Tocar som fora da janela das 04h00 às 06h00.
- GitHub (push, PR, release, comentário em issue), `gh auth switch`, `git add -A`, `--no-verify`.
- Editar texto com sed ou Python (só Edit/Write).
- O teste do fone Bluetooth (#11).

## Pronto quando

A Parte A está commitada e provada, a noite rodou (ou foi registrado por que não rodou), as linhas cruas e a leitura
estão no roadmap das issues e uma linha leiga está no `cerebro/pessoal/contigo.md`, no item do Reco: passou ou não,
e o que ele decide. Escreva também o diário (`cerebro/pessoal/diario/<data>/<HHMM>-<sid8>-reco-noite.md`), compile
com `compilar_fragmentos.py raiz --escrever` e atualize o hub do Reco.

## Resultado (25/11/2026 05:15, dev-17, sessão 9ad8ba25)

**Parte A pronta e provada; a noite rodou às 04h02 e, pela régua escrita, não passou, mas o defeito do #17 sumiu nos
números. Fica no ramo `wt/issues-17-21-22-34` (topo `6c95b82`, resultado em `51fb331`), sem instalador, sem push.**

- **Parte A (commits `45b0777` a `6c95b82`):**
  - Causa achada: o intervalo de troca da GIL de 5 ms. Conserto em `captura.py` (`gil_curto`/`gil_normal`), provado sem
    som por `tools/test_captura_gil.py` com controle negativo.
  - Contadores `buraco_s`/`espera_s`/`lag_max_ms`/`eventos` no `Relogio` e no `diag_relogio.py`.
  - Carga parada explicada (o mic acorda ~0,2 s depois do Parar) e adendo 4 no roadmap, com os mesmos limites.
  - O som da medição toca em processo à parte (`tools/toca_processo.py`).
  - Provas: `test_captura` falhas 0, `test_captura_gil` falhas 0, `test_encoder`, `test_alinhamento` (versão do
    master), `test_engine_protocol` (1 falha isolada de "hello" lento com a máquina carregada, 2 de 2 depois), ruff;
    `reco.py` com as mesmas 5181 linhas; `~/.reco_config.json` com o mesmo md5.
  - Revisão adversarial sem contexto, duas vezes: achados corrigidos.
- **Parte B (04:02 a 05:06; base `5930520` contra depois `6c95b82`; 27 corridas, nenhuma sem `D1`):** base sob `gil` 3 de
  3 inconclusivas com Parar de 13 a 30 s; depois 8 de 8 `PASSOU`, `gil` com Parar de ~0,5 s, carga parada corrigida em
  −4/+3/+5 ms, `--sem-dreno` com 313 ms, duração em ±2% e canais iguais. Pela letra falha em três pontos: `glitches`
  de 1 a 5 («melhorou, não resolveu»), 2 de 15 corridas com 0,76 e 0,77 s de silêncio inicial no sistema contra o teto
  de 0,6 s, e `cpu_medio` de 76 a 81 contra 90 nas 10 `cpu`. Linhas cruas e leitura: roadmap
  `2026-11-16-issues-17-21-22-34.md` § «Resultado (25/11, 04:02 a 05:06)».
- **Avisos e limpeza:** dev-9c avisada antes e depois (dev-0d não estava ativa; nenhuma outra `busy`); nenhum processo de
  carga nem filho do som sobrando; nada de `~/Documents/Reco` aberto.
- **Pendente com o Gabriel** (linha no `cerebro/pessoal/contigo.md`): decidir se a 0.3.3 sai assim mesmo (recomendo) ou se
  há noite nova com adendo; teste do fone (#11); as provas de repouso `test_gravacao_real.py 30` e
  `test_gravacao_alinhada.py 50`.
