# #17 do Reco: fechar os três pontos da régua (sem som) e rodar noite nova às 04h, até concluir

Pedido despachado pela dev-2f (conversa c38e9592) em 25/11/2026 ~08h40. Projeto: Reco (`C:\Dev\reco`). Antes de
editar, leia o hub `C:\Dev\cerebro\projetos\reco.md`, o `CLAUDE.md` do Reco e `docs/ARMADILHAS.md` (é gerada:
entrada nova por `python tools/visoes.py novo`).

## Contexto (para quem nunca viu a conversa)

- **O defeito (dosxnjos/reco#17):** com o PC pesado, a gravação perde pedaços, os canais (L = microfone, R = som do PC)
  desalinham e o Parar demora ou perde a gravação.
- **O conserto** mora no ramo local `wt/issues-17-21-22-34`, na cópia `C:\Dev\reco\.claude\worktrees\issues-reco`
  (topo `3dece48`; código em `6c95b82`). Nada de push.
- **Leia inteiro, antes de tudo:** o pedido anterior `roadmap/2026-11-25-issue-17-conserto-e-noite.md` (Parte A, Parte
  B, o que não fazer e a seção `## Resultado`). A preparação e a execução da noite são **as mesmas** de lá (§ Parte B,
  itens 2 e 3), e as proibições de lá continuam valendo aqui.
- **Leia também** no roadmap `roadmap/2026-11-16-issues-17-21-22-34.md`: o passo 3 (régua F5-D9 e adendos 1 e 2), a
  seção «Noite de 17/11» (adendo 3), o adendo 4 e a seção «Resultado (25/11, 04:02 a 05:06)», com as linhas cruas.
- **A noite de 25/11** mostrou que o defeito sumiu: o depois deu 8 de 8 `PASSOU`, o Parar sob `gil` ficou em ~0,5 s e a
  carga parada em −4/+3/+5 ms. Pela régua escrita, porém, ela falhou em três pontos:
  1. `glitches` de 1 a 5 por corrida (a régua pede zero);
  2. 2 de 15 corridas com 0,76 e 0,77 s de silêncio inicial no canal do sistema (o teto é 0,6 s);
  3. `cpu_medio` de 76 a 81 nas 10 corridas `cpu`, abaixo dos 90 que a régua exige da carga.
  
  Ficaram pendentes também as provas de repouso `test_gravacao_real.py 30` e `test_gravacao_alinhada.py 50`.

## O que o Gabriel autorizou (25/11 ~08h35, nesta forma)

Ele recebeu o resultado com duas opções: «pode lançar» ou «noite nova». A resposta dele foi: «pode seguir testando pra
gente concluir isso, precisa de alguma condição adicional?»

Na conversa anterior, ele já tinha fixado o horário: «vai ter que ser feito umas 4 da madrugada».

**Leitura:** vale como «pode tocar» som **sintético** em noites de teste começando às **04h00**, até o #17 ficar
concluído, com teto de **3 madrugadas** (26, 27 e 28/11). Não cobre gerar nem instalar o instalador. A #11 (fone
Bluetooth) fica de fora.

## Parte A: sem som, antes de cada noite (pronta e commitada até as 03h30)

Para cada um dos três pontos, descubra **por medição** se é defeito de áudio, defeito da ferramenta de medição ou régua
mal calibrada, e aja assim:

1. **`glitches`:**
   - Descubra o que o contador conta: descontinuidade do WASAPI, salto do `Relogio` ou outra coisa.
   - Descubra se o zero é alcançável neste PC em repouso. Use a corrida `nenhuma` do depois e as linhas cruas de
     25/11, e replays sem som, se der.
   - Se houver defeito, conserte.
   - Se o zero for inalcançável até em repouso, escreva por que, com número.
2. **Silêncio inicial de 0,76 s:**
   - Prove sem som de onde vem: o início do `sinal-denso.wav`, o atraso para o player à parte (`tools/toca_processo.py`)
     começar ou o atraso do loopback.
   - Se for da ferramenta (o player à parte nasce depois do Gravar), conserte a ferramenta, por exemplo esperando o
     player estar pronto. A régua não muda.
3. **`cpu_medio` abaixo de 90:**
   - O limite mede se a carga foi pesada o bastante, então **não se afrouxa**.
   - Conserte o gerador de carga, por exemplo com mais processos ou com a medida da CPU tomada como na régua, até ele
     chegar a ≥ 90 neste PC. Prove sem som, rodando só a carga e medindo.
4. **Régua:** só muda por um **adendo 5 datado e commitado antes da noite**, com o motivo medido para cada ponto. Nunca
   afrouxe um limite porque «o número não bate». Um ponto que só a régua explica, sem medição, fica como está.
5. **Provas obrigatórias:** as mesmas do pedido anterior (§ Parte A, item 4), com home falsa e o `~/.reco_config.json`
   intacto (mesmo md5), mais a **revisão adversarial** por subagente sem contexto (`revisor-diff`) antes de dar a Parte A
   por pronta.
6. **Leitor em Rust da Fase 5:** se ele for o único caminho para algum ponto, registre e não rode noite por esse ponto.

## Parte B: noite às 04h00

1. **Quando:** às 04h00 da primeira madrugada (26/11, se a Parte A estiver pronta até as 03h30). Agende com `CronCreate`
   nesta aba e **não feche a aba** até a noite acabar. Nenhuma corrida começa depois das **05h40** e nenhum som toca
   fora da janela das 04h00 às 06h00.
2. **Preparação e execução:** iguais às do pedido anterior (§ Parte B, itens 2 e 3).
   - Base: `git archive` do `origin/master`; depois: topo do ramo.
   - Conferir que nada em `~/Documents/Reco` mudou nos últimos 5 minutos, só pela data.
   - Avisar a dev-0d e a dev-9c antes e depois; se não estiverem no `ListAgents`, avisar as sessões `busy`.
   - Fumaça, depois rodadas, com `Monitor` com prazo.
   - No fim, conferir que não sobrou carga.
3. **Provas de repouso:** junte `test_gravacao_real.py 30` e `test_gravacao_alinhada.py 50` à noite, depois das rodadas
   e dentro da janela. Antes, leia o que cada uma toca: **só som sintético**. Se uma delas precisar de voz ou de
   gravação real, ela não roda, e o motivo vai para o relato.
4. **Leitura:** pela F5-D9, os adendos 1 a 4 e o adendo 5, se houver, sem mudar nada depois de ver número. As linhas
   cruas vão para uma seção «Resultado (data)» no roadmap `2026-11-16-...`. Commit por pathspec.
5. **Se não passar:**
   - Se a falha for nova ou tiver causa consertável sem Rust, volte à Parte A e rode a próxima madrugada, até o teto de
     28/11.
   - Se for a mesma falha sem nada novo para mudar, pare e relate.
6. **Se passar:** não gere instalador. Escreva no `cerebro/pessoal/contigo.md`, no item «Reco #17» já existente
   (atualize esse item, não crie outro), uma linha leiga: «passou; pode lançar e instalar a 0.3.3?» (P).

## O que NÃO fazer

Tudo da seção «O que NÃO fazer» do pedido anterior, e mais:
- Instalar, gerar instalador ou abrir o app.
- Rodar uma quarta madrugada.

## Pronto quando

- A noite passou ou o teto de 3 madrugadas acabou, com o porquê.
- As linhas cruas e a leitura de cada noite estão no roadmap das issues.
- O item «Reco #17» do `contigo.md` foi atualizado em linguagem leiga.
- O diário está escrito (`cerebro/pessoal/diario/<data>/<HHMM>-<sid8>-reco-noite.md`), compilado com
  `compilar_fragmentos.py raiz --escrever`.
- O hub do Reco foi atualizado.
- `## Resultado (<data hora>)` foi gravado no fim deste md, e o aviso único foi mandado à mãe, como manda a skill
  `despachar`.
