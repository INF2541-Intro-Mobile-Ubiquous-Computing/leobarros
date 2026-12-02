# **Roteiro de apresentação — Sistema Pub/Sub Distribuído para Enxames de UAVs**

**Revisão de 02/12/2026:** a arquitetura usa alcance uniforme de até 30 m, com SYNC/REPLICATE retransmitidos pelo perímetro. As métricas dos slides abaixo são históricas, anteriores à revisão; não devem ser apresentadas como medições do novo cenário. A validação atual está em `docs/impactos-range-30m.txt`.

**Duração sugerida:** 12–15 minutos\
**Estrutura:** 11 slides principais + 2 slides de apoio\
**Foco:** desafios, soluções adotadas, arquitetura final, resultados experimentais e interpretação das métricas.

Como o público já conhece a especificação, sugiro uma apresentação com pouco texto, privilegiando diagramas, gráficos e conclusões. Não é necessário percorrer as etapas de desenvolvimento nem apresentar classes, métodos ou detalhes de implementação.

A narrativa central pode ser: **o que foi necessário resolver para tornar o sistema distribuído funcional, como ficou a solução e o que os resultados revelam sobre seu comportamento.**

## **Parte 1 — Solução implementada**

## **01**

**Título e visão geral** \~30 segundos

*Distributed Publish/Subscribe for UAV Swarms over SwCore Routing*

Apresentar o objetivo em uma frase: implementar uma camada Pub/Sub distribuída sobre o SwCore, com três PSPeers, comunicação em múltiplos saltos e suporte a satélites com conectividade intermitente.

**Visual:** captura da simulação com a formação circular e os satélites.

## **02**

**Arquitetura final do sistema** \~1 minuto

Explicar apenas os componentes essenciais: clientes publicadores/assinantes, três PSPeers com estado próprio, roteamento distribuído e entrega por rádio simulado.

Destacar que o publicador não precisa conhecer os assinantes e que os PSPeers mantêm cópias de publicações e assinaturas.

**Visual:** diagrama simplificado com clientes, PSPeers e camada SwCore.

## **03**

**Principais desafios e soluções** \~2 minutos

| Desafio                             | Solução adotada                                          |
| ----------------------------------- | -------------------------------------------------------- |
| Rotas dinâmicas e falhas            | Anúncios distribuídos de enlaces e caminhos alternativos |
| Satélites desconectados             | Histórico, FETCH e controle local de mensagens recebidas |
| Estado consistente entre peers      | SYNC versionado e replicação de publicações              |
| Eventos recebidos fora de sequência | FETCH também transporta a assinatura atual               |
| Duplicatas nas reconexões           | Identificadores únicos e ledger no cliente               |

Ressaltar que **o envio pelo rádio não equivale à entrega à aplicação**. Essa distinção foi decisiva tanto para a implementação quanto para a avaliação.

## **04**

**Cenário e configuração final** \~1 minuto

## **9 + 4**

UAVs no core + satélites

## **3**

PSPeers a 120°

## **30 m**

Alcance máximo de todas as comunicações

## **Até 8 saltos**

SYNC / REPLICATE retransmitidos pelo perímetro (revisão de 02/12/2026)

## **30 s**

Intervalo entre falhas

## **1 s**

Duração de cada falha

## **300 s**

Tempo simulado

## **172**

Testes aprovados

**Visual principal:** topologia circular com os três PSPeers e os quatro satélites. Indicar que somente os seis nós comuns do core participam do sorteio de falhas.

Mencionar que a referência v2 foi uma execução de 300 segundos; a configuração atual possui uma diferença no parâmetro REAL_TIME, que não altera a unidade simulada das métricas.

## **Parte 2 — Resultados e interpretação**

Esta deve ser a parte mais importante da apresentação, ocupando aproximadamente metade do tempo.

## **05**

**Taxa de entrega — Message Delivery Ratio (MDR)** \~1min30s

# **59,09%**

715 / 1.210 publicações

715 completamente entregues495 não completamente entregues

Explicar que a MDR adotada é rigorosa: uma publicação conta como entregue somente quando **todos os assinantes elegíveis** a receberam.

Interpretação: o sistema realizou 14.346 recebimentos individuais, mas isso não significa que todas as publicações tenham alcançado todos os destinatários. As 495 restantes podem incluir entregas parciais ou nenhuma entrega completa.

**Mensagem do slide:** a MDR evidencia uma limitação de completude, mas não indica, isoladamente, a porcentagem de transmissões individuais que falharam.

## **06**

**Latência de notificação** \~1min30s

0 s30 s60 s90 s120 sMédiap95p99

Segundos simulados. Percentis são pontos da distribuição, não médias.

Explicar os percentis: 95% das amostras tiveram latência de até 63,36 s; 99%, de até 108,19 s.

A diferença entre média e percentis superiores revela uma cauda longa: algumas entregas demoram muito mais que as demais.

**Interpretação:** histórico e desconexões são mecanismos compatíveis com essa dispersão, mas o experimento não isolou quantitativamente suas contribuições.

## **07**

**Entregas fora de ordem e histórico** \~1 minuto

# **32,94%**

Recebimentos fora de ordem

# **7.220**

Recebimentos históricos

Dos 14.346 recebimentos, 4.725 ocorreram fora da ordem de publicação de seu respectivo fluxo. Aproximadamente metade dos recebimentos foi histórica (50,3%).

**Interpretação:** mensagens antigas podem chegar após mensagens recentes, especialmente nas reconexões. Isso não significa corrupção de dados.

Importante: não afirmar que todo recebimento fora de ordem foi causado pelo histórico, pois o relatório não demonstra essa associação individual.

## **08**

**Recuperação após falhas de rádio** \~1min30s

## **0,794 s**

Recuperação média

## **0,800 s**

p95 e p99

## **9/9**

Recuperações concluídas

Explicar que a recuperação exige não somente rotas novamente válidas, mas também igualdade dos estados de assinaturas entre PSPeers.

**Interpretação:** todas as nove falhas avaliáveis tiveram recuperação completa, com média inferior à duração de 1 segundo da interrupção.

Ressalva: essa métrica observa rotas e estados, não mede uma confirmação ativa de entrega de mensagens ponta a ponta.

## **09**

**Número de saltos (hops) e eficiência do roteamento** \~1 minuto

Apresentar a nova métrica: número médio de saltos dos pacotes endereçados que efetivamente chegaram ao destino de transporte.

Esclarecer que inclui mensagens de controle, que um pacote pode conter várias publicações e que os broadcasts SYNC/REPLICATE não entram na contagem.

**Atenção:** a avaliação v2 arquivada foi anterior à inclusão dessa métrica. Portanto, não existe valor de hops documentado para aquela execução.

Sugestão: apresentar a definição e a validação da métrica, sem inventar resultado. Caso seja realizada uma nova execução, acrescentar média, p95, p99 e número de amostras, identificando-a separadamente.

## **Parte 3 — Síntese crítica**

## **10**

**O que funcionou e quais limitações permanecem** \~1 minuto

Organizar em duas colunas.

| Resultados positivos                  | Limitações                                  |
| ------------------------------------- | ------------------------------------------- |
| Estado replicado entre três PSPeers   | Sem garantia de entrega completa            |
| Entrega com filtros e histórico       | Latências elevadas em parte das entregas    |
| Reconexão sem duplicatas de aplicação | Possibilidade de entregas fora de ordem     |
| Rotas alternativas durante falhas     | PSPeers não participam das falhas sorteadas |
| 167 testes automatizados aprovados    | Apenas uma execução de referência           |

Ressaltar que os testes demonstram funcionamento dos cenários avaliados, mas não substituem uma análise estatística com várias sementes e diferentes cargas.

## **11**

**Conclusões** \~1 minuto

Encerrar com três mensagens:

1. **Viabilidade:** a implementação demonstrou o funcionamento de Pub/Sub distribuído sobre o SwCore, com três peers, filtros, histórico e reconexão.
2. **Resiliência:** o roteamento em malha permitiu recuperação rápida das falhas temporárias avaliadas.
3. **Desempenho:** a MDR de 59,09%, a latência de cauda longa e os 32,94% de recebimentos fora de ordem mostram que a entrega completa e o comportamento temporal ainda exigem atenção.

Conclusão sugerida para dizer oralmente: *“O principal resultado foi demonstrar a integração funcional de Pub/Sub distribuído com mobilidade e conectividade intermitente. As métricas mostram tanto a capacidade de recuperação da rede quanto os limites de completude e previsibilidade das entregas.”*

## **Slides de apoio (somente para perguntas)**

**A1 — Definições das métricas.** Incluir as fórmulas de MDR, fora de ordem, latência, recuperação e hops, com suas unidades e denominadores. É especialmente útil para justificar por que a MDR não equivale à taxa de sucesso de mensagens individuais.

**A2 — Configuração detalhada e validação.** Apresentar parâmetros complementares (sementes, intervalos de anúncios, TTL de rotas, limite de hops) e grupos de testes. Evitar consumir tempo da apresentação principal com isso.

## **Minha sugestão de distribuição do tempo**

Arquitetura, desafios e cenário

4min30s

Métricas e interpretações

6min30s

Limitações, conclusões e transições

2min30s

Tempo total estimado: 13min30s, sem perguntas.

**Recomendação:** dê maior destaque aos slides 5 a 8. São eles que transformam a apresentação de uma demonstração de implementação em uma avaliação crítica do sistema. Especialmente importante é não tratar a MDR de 59,09% como um simples índice de pacotes perdidos nem interpretar a recuperação de 0,794 s como garantia de entrega durante as falhas.

Também sugiro não misturar os resultados históricos da etapa 22 com a avaliação v2 e deixar explicitamente identificado que a métrica de hops foi implementada posteriormente. Isso evita conclusões baseadas em execuções diferentes.
