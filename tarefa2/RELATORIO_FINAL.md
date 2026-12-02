# Relatório de desenvolvimento e avaliação da tarefa 2

**Sistema Publish/Subscribe distribuído para enxames de UAVs sobre SwCore Routing**  
**Data de consolidação:** 25 de novembro de 2026.

**Revisão de alcance:** 2 de dezembro de 2026 — teto uniforme de 30 m e retransmissão de SYNC/REPLICATE pelo perímetro. Ver `docs/impactos-range-30m.txt` para impactos e validação da revisão.

## 1. Objetivo e escopo do relatório

A tarefa 2 implementou um sistema Pub/Sub distribuído na simulação de UAVs baseada no SwCore Routing. Publicadores enviam mensagens identificadas por tópico e região de origem; três nós especializados, denominados PSPeers, mantêm publicações e assinaturas e determinam quais assinantes devem recebê-las. O publicador conhece o PSPeer de atendimento, mas não precisa conhecer a lista de destinatários.

O trabalho compreendeu preparação da base, modelagem, armazenamento local, integração por rádio simulado, sincronização, replicação, entrega, reconexão, geração de tráfego, observabilidade e avaliação. Uma revisão posterior acrescentou caminhos distribuídos em malha, escolha do PSPeer mais próximo, indisponibilidades temporárias de rádio, formação circular e métricas finais. Por último, foi incluída a média de saltos das mensagens de transporte.

Este relatório consolida a documentação e o código presentes em `tarefa2`. Resultados históricos são identificados como tal. A avaliação v2 preservada corresponde a uma execução de 300 segundos simulados; ela não é confundida com a configuração atual nem com resultados de testes unitários. A elaboração original deste documento não executou novamente a simulação de avaliação; a validação da revisão de alcance é registrada separadamente.

### 1.1. Fontes e precedência

| Fonte local | Uso neste relatório |
| --- | --- |
| [Especificação original extraída](especificacao_extraida.txt) e [contexto inicial](CONTEXTO.md) | Requisitos e dúvidas da primeira versão |
| [Preparação](PREPARACAO.md) | Cópia da base, ambiente e validação inicial |
| [Continuidade](CONTINUIDADE.md) | Reconstrução das etapas 01–22, decisões e resultados intermediários |
| [Especificação v2](docs/especificacao-v2.txt) | Requisitos revisados de rotas, falhas e avaliação |
| [Plano v2](docs/plano-v2.txt) | Análise de lacunas e cinco etapas de revisão |
| [Auditoria v2](docs/auditoria-v2.txt) e [avaliação v2](docs/avaliacao-v2.json) | Evidências e números da execução de referência |
| [README](README.md), código e testes | Contratos e comportamento implementados |
| [Leitura de log](LEITURA_LOG.md) | Exemplo histórico comentado da operação |

`docs/architecture.md` descreve principalmente a base inicial. As referências nesse documento à ausência de Pub/Sub ou ao uso obrigatório de um hub são históricas. Da mesma forma, `CONTINUIDADE.md` encerra seu relato na etapa 22; os desenvolvimentos posteriores estão no plano e na auditoria v2. A reconstrução do plano inicial abaixo se apoia nesses registros, sem tratar etapas futuras antigas como realizações comprovadas.

## 2. Especificação do sistema

### 2.1. Separação entre aplicação e comunicação

O sistema foi organizado em duas responsabilidades:

- **SwCore e transporte:** vizinhança, caminhos, encaminhamento por múltiplos saltos, alcançabilidade de satélites e retenção temporária de entregas quando não há rota utilizável.
- **Pub/Sub:** tópicos, publicações, assinaturas, filtros, histórico, identificação dos destinatários e controle das mensagens já recebidas.

A comunicação entre protocolos ocorre por mensagens do simulador. Cada PSPeer possui seus próprios objetos de armazenamento. O coletor global no contexto de uma execução é exclusivamente observacional e não fornece informação privilegiada às decisões do protocolo.

### 2.2. Topologia e mobilidade

A especificação prevê um core com centro fixo e rotação em torno desse centro, além de quatro satélites alinhados às direções N, E, S e W. Os satélites começam afastados, aproximam-se em linha reta, aguardam oportunidade de contato, trocam mensagens e voltam a se afastar. Dois percorrem eixos horizontais e dois, verticais.

A base inicial usava um hub central e oito nós de borda. Por solicitação posterior, o cenário Pub/Sub passou a usar **nove nós igualmente espaçados no perímetro de um círculo**, sem hub central. Os PSPeers ocupam os slots 0, 3 e 6: a separação angular entre eles é de 120 graus. Slot representa posição na formação, não um ID fixo de rádio.

### 2.3. Publicações, assinaturas e filtros

Existem somente os tópicos fixos `T1` e `T2`. Publicações do core e alterações de assinaturas são geradas periodicamente, com escolhas pseudoaleatórias reproduzíveis.

Os sensores possuem IDs lógicos únicos. Dados de sensor par geram publicação em `T2`; dados de sensor ímpar, em `T1`. A região da publicação é a face do satélite que coletou os dados. Publicações produzidas pelos UAVs do core usam a região `C`.

Uma assinatura associa um assinante, um tópico e um conjunto de regiões aceitas. Uma publicação é elegível quando seu tópico coincide com o da assinatura e sua região pertence ao filtro. Na primeira consulta, o assinante recebe o histórico elegível disponível; nas consultas posteriores, recebe somente itens que ainda não confirmou como recebidos.

### 2.4. Distribuição e revisão dos requisitos

Os três PSPeers devem manter cópias completas dos tópicos e das assinaturas. Pela revisão da especificação de 02/12/2026, todas as comunicações têm alcance de até 30 m; atualizações de assinaturas e réplicas de publicações são retransmitidas pelos nós do core ao longo do perímetro. Perdas ainda podem impedir a convergência, pois não há confirmação ou reparação periódica.

A versão inicial deixava as métricas em aberto e não exigia indisponibilidades periódicas. A v2 acrescentou:

1. Tabelas de roteamento com caminhos para o PSPeer mais próximo e para os satélites.
2. Um nó aleatório do core incomunicável por um segundo a cada 30 segundos simulados.
3. Recálculo de rotas para contornar o nó indisponível.
4. Coleta de MDR, entrega fora de ordem, latência e recuperação.

A dispensa de ACKs Pub/Sub e de tolerância a falhas de PSPeers foi mantida. Para resolver a tensão entre “nó aleatório do core” e a dispensa de desconexão dos peers, o sorteio de falhas foi limitado aos seis nós comuns do core. Essa interpretação faz parte dos limites da avaliação.

## 3. Preparação e plano inicial

### 3.1. Preservação da base

Em 15/11/2026, foram copiados 34 arquivos de `routing-ricardo` para `tarefa2`, abrangendo `src`, `utils`, README, dependências e configuração de arquivos ignorados. Os arquivos copiados foram comparados por SHA-256. Metadados Git, ambientes virtuais, caches e resultados de execuções anteriores não foram transportados.

O registro de preparação documenta a verificação de 98 arquivos da origem antes e depois da cópia, sem alterações. As duas pastas pertencem ao mesmo repositório Git raiz, mas são cópias físicas separadas. A preparação não criou commits nem alterou remotos.

O ambiente registrado nessa etapa foi Python 3.13.15 com GrADyS-SIM 0.8.0. `requirements.txt` declara `gradysim` sem fixar versão; esses números descrevem o ambiente validado, não garantem o comportamento de uma instalação futura.

### 3.2. Estratégia de implementação incremental

O plano adotou uma progressão do domínio local para a comunicação distribuída. Primeiro, foram caracterizados os contratos da base; depois, implementados os modelos e stores; em seguida, conectados os peers por rádio; por fim, incorporados clientes móveis, geradores de tráfego e auditoria integrada.

As principais diretrizes foram preservar a base de referência e a dependência instalada, concentrar parâmetros em `utils/common/config.py`, usar estado por instância, evitar comunicação por registradores globais, manter sementes configuráveis e validar cada incremento antes de avançar. O desenvolvimento foi conduzido em etapas revisáveis, sem commits automáticos.

O roteiro inicial citado nos registros possuía 26 etapas. Há evidência detalhada de conclusão até a etapa 22. As atividades posteriores de avaliação devem ser atribuídas à revisão v2 e à extensão de hops, sem presumir que as etapas 23–26 do roteiro antigo tenham sido executadas individualmente.

## 4. Etapas da implementação

### 4.1. Primeira sequência: da base ao cenário integrado

| Etapa | Trabalho realizado | Resultado principal |
| --- | --- | --- |
| 01–03 | Cópia, baseline SwCore e mapeamento arquitetural | Base executável e contratos de extensão identificados |
| 04 | Ativação Pub/Sub e parâmetros centralizados | Inicialmente, `--pubsub` selecionava estrela e SwCore |
| 05–06 | Modelos, envelopes e `TopicStore` | Publicações validadas, serializáveis e deduplicadas |
| 07–08 | `SubscriptionStore` e `ConsumptionStore` | Filtros e consultas de histórico não lido |
| 09–10 | `PSPeerService` e regressões locais | Serviço independente do simulador |
| 11 | Designação de três PSPeers | Estado próprio, identificação nos logs e distinção visual |
| 12 | Transporte endereçado entre nós do core | Rádio simulado, encaminhamento e deduplicação |
| 13 | Adaptador cliente/PSPeer | SUBSCRIBE, PUBLISH e FETCH conectados ao serviço |
| 14 | Sincronização de assinaturas | Deltas versionados e aplicação idempotente |
| 15 | Replicação de publicações | Histórico disponível em peers diferentes do receptor original |
| 16 | Entrega push e cliente de satélite | DELIVER individual e operação durante contato |
| 17 | Reconexão e consumo incremental | Ledger no cliente, recibos no FETCH e buffer isolado |
| 18 | Identidade dos sensores | IDs estáveis no layout e regra par/ímpar |
| 19 | Publicações a partir de coletas reais | Fila local de lotes com IDs preservados |
| 20 | Publicações aleatórias do core | Temporizador e RNG independente por nó |
| 21 | Assinaturas dinâmicas | Filtros reproduzíveis e recuperação de SUBSCRIBE pelo FETCH |
| 22 | Observabilidade e auditoria integrada | Verificação de réplicas, filtros, histórico e contatos reais |

Na etapa 19, uma publicação representa um lote coletado de um sensor, com `sensor_id` e `packet_count`; não corresponde necessariamente a uma única leitura. A fila de publicações do satélite é separada dos buffers do protocolo legado.

Na etapa 20, cada nó passou a produzir IDs `core:<node_id>:<contador>`, região `C`, tópico escolhido entre T1/T2 e valor pseudoaleatório. Na etapa 21, os filtros passaram a variar ao longo da execução; o satélite desconectado conserva o último filtro de cada tópico para retomada no contato seguinte.

### 4.2. Revisão v2

| Etapa v2 | Lacuna tratada | Implementação e evidência registrada |
| --- | --- | --- |
| 1 — Mobilidade inicial | Satélites começavam no dock | Partida afastada e primeira aproximação; 149 testes |
| 2 — Rotas distribuídas | Clientes dependiam do primeiro peer e de rotas via hub | Anúncios de enlaces, BFS local, caminhos completos e peer mais próximo; 153 testes |
| 3 — Falhas temporárias | Não havia interrupção periódica de rádio | Bloqueio bidirecional por um segundo, expiração e desvio; 158 testes |
| 4 — Topologia circular | Persistia o nó central | Nove nós no perímetro e peers equidistantes; 160 testes |
| 5 — Métricas e auditoria | Métricas legadas não avaliavam Pub/Sub | Coletor, relatório INFO, exportação JSON e auditoria; 165 testes |

Cada etapa v2 também registra execução integrada de 300 segundos simulados. A etapa final preservou seus resultados em `docs/avaliacao-v2.json`.

### 4.3. Extensão posterior: número médio de saltos

O contador `hops` já existia nos envelopes de transporte, mas não era agregado no relatório Pub/Sub. A extensão adicionou observações quando o pacote endereçado chega ao destino, depois da deduplicação do transporte; despachos locais geram amostra zero.

O coletor passou a exportar `transport_hops` e a imprimir uma quinta linha INFO. Foram acrescentados testes de relatório e exportação, além de cenários de zero, um e dois saltos, duplicação e ausência de entrega. A suíte completa executada após essa alteração passou com **167 testes**.

## 5. Desafios técnicos e soluções

### 5.1. Extender protocolos compostos por herança múltipla

A base utiliza mixins para mobilidade, vizinhança, docking e roteamento. A ordem de resolução de métodos é relevante: o hook efetivo de entrada de uploads no SwCore é `on_dock_upload`, enquanto outro método de mesmo propósito aparente pode resolver para uma implementação vazia na composição.

A solução foi caracterizar os contratos com testes, usar callbacks cooperativos com `super()` e concentrar a composição nas fábricas de `src/uav.py`. As extensões Pub/Sub são selecionadas na construção dos protocolos, preservando os modos legados quando desabilitadas.

### 5.2. Distinguir envio, armazenamento e recebimento

O retorno positivo de uma chamada de envio indica submissão local ou ao próximo salto; ele não confirma entrega à aplicação. Remover um item do buffer também não comprova consumo.

O cliente registra IDs recebidos somente depois do retorno bem-sucedido de `on_pubsub_delivery`. No próximo FETCH, envia esses IDs ao peer, que atualiza seu conhecimento de consumo antes de consultar o histórico. Esse mecanismo evita um ACK de aplicação separado e permite repetir o relatório de recebimento se uma consulta for perdida.

### 5.3. Reconexão e troca de PSPeer

Sem um ledger persistente durante a execução, consultar outro peer poderia entregar novamente todo o histórico. O cliente mantém `_received_ids` por tópico ao longo dos contatos e mudanças de peer. A retomada reapresenta assinaturas e recibos.

O peer aceita relatos de IDs ainda ausentes do seu histórico, cobrindo a chegada tardia de uma réplica. O consumo não é instantaneamente global: peers não consultados podem manter informação antiga, e o cliente continua responsável por eliminar duplicatas.

### 5.4. FETCH chegando antes de SUBSCRIBE

Eventos de rádio com o mesmo timestamp podem ser processados em ordem diferente da ordem de envio. Durante a etapa 21, isso permitiu que uma consulta de histórico chegasse antes da assinatura correspondente.

Foi acrescentada uma assinatura opcional ao `FetchEnvelope`. O peer aplica o filtro transportado pela própria consulta antes de responder. Assim, o FETCH também recupera um SUBSCRIBE perdido, sem uma rodada adicional de confirmação. A solução não implementa ordenação causal geral de múltiplas alterações de filtro em trânsito.

### 5.5. Sincronização por múltiplos saltos no perímetro

O alcance comum é 30 m, enquanto o diâmetro do core é 58,5 m. Um broadcast comum não alcançaria necessariamente todos os peers.

Na versão anterior, SYNC/REPLICATE usavam alcance especial de 59,5 m. Essa exceção foi removida em 02/12/2026. O handler limita todo comando, inclusive mídias explicitamente fornecidas, a `min(alcance solicitado, COMM_RANGE, 30 m)`, preservando atraso e perdas. Vizinhos consecutivos estão a 20,008 m; os segundos vizinhos estão a 37,603 m. Portanto, as conexões entre nós do core passam pelos vizinhos do círculo.

SYNC/REPLICATE usam `flood_id`, `source_id` original e contador de saltos. Cada nó do core aceita uma única cópia e retransmite enquanto o contador for menor que `PUBSUB_FLOOD_MAX_HOPS = 8`; a origem marca o identificador antes de enviar. PSPeers aplicam o conteúdo; nós comuns somente o retransmitem. Satélites não retransmitem esses pacotes. Há caminhos nos dois sentidos, sem ACK ou reparação periódica. A deduplicação ocupa memória proporcional aos floods vistos durante a execução.

### 5.6. Réplicas, conflitos e responsabilidade por push

As assinaturas usam versões Lamport e desempate por ID do peer. Aplicar uma versão antiga ou repetida não deve substituir um estado mais novo nem reiniciar o consumo. A versão identifica também o peer responsável pela entrega push, evitando que todas as réplicas produzam indiscriminadamente a mesma entrega.

As publicações são deduplicadas por `message_id`. Uma réplica nova é armazenada e pode gerar push para os assinantes sob responsabilidade local, mas não origina um novo flood de aplicação. O transporte retransmite o flood original independentemente da aceitação no store. O histórico usa cópias profundas para impedir que alterações externas de payload contaminem o armazenamento.

### 5.7. Contornar falhas sem consultar um oráculo de rotas

Cada nó mantém estado de enlaces recebido pelo rádio. Anúncios vencem após 0,75 s; a busca em largura usa apenas enlaces recíprocos válidos e primeiros saltos ainda presentes na vizinhança. A falha de rádio não notifica diretamente o roteamento: a ausência de atualizações leva à reconstrução das rotas.

O handler bloqueia tanto envio quanto recepção, incluindo verificação na chegada de pacotes atrasados. Estado e mobilidade continuam ativos. Testes verificam entrega por caminho alternativo antes do retorno do relay.

### 5.8. Identificadores de sensores

A base calculava nomes a partir do ID de rádio com um deslocamento que podia produzir `sensor_-1`. A correção vinculou a identidade lógica à chave canônica `sensor_N` do layout. A paridade passou a depender dessa identidade, sem depender da ordem de inserção de nós no simulador. Nomes ambíguos e IDs inválidos são rejeitados.

### 5.9. Logs duplicados e ruído do simulador

O GrADyS-SIM reconfigura o logger durante a construção da simulação. A configuração local é reaplicada antes/depois de `build()`, preservando handlers de arquivo e removendo duplicação de console. Logs técnicos ficam em DEBUG; INFO apresenta eventos de aplicação, mudanças de disponibilidade e resultados finais. A dependência instalada não precisou ser modificada.

### 5.10. Preservação funcional versus equivalência numérica

Na etapa 22, uma comparação registrou 55 uploads/53 entregas sem Pub/Sub e 53 uploads/47 entregas com Pub/Sub, com diferenças em 33 registros compartilhados. Portanto, não há evidência de equivalência numérica exata entre os cenários.

A investigação identificou que o escalonador compara eventos pelo timestamp e não assegura estabilidade entre empates. Acrescentar eventos pode alterar a ordem de contatos e partidas. Essa é uma explicação possível para diferenças, não uma demonstração causal de cada caso. O projeto não modificou amplamente o scheduler da dependência.

## 6. Arquitetura final

### 6.1. Visão por camadas

```mermaid
flowchart TD
    S[Sensores: IDs e lotes] --> SAT[Satélites: coleta e cliente Pub/Sub]
    G[Geradores do core e de assinaturas] --> A[Adaptador Pub/Sub]
    SAT --> A
    A --> P[Serviço local dos PSPeers]
    P --> T[TopicStore]
    P --> U[SubscriptionStore]
    P --> C[ConsumptionStore]
    A --> TR[Transporte endereçado Pub/Sub]
    TR --> R[Rotas mesh e interface SwCore]
    R --> RADIO[Rádio simulado e indisponibilidades]
    P --> B[SYNC e REPLICATE de um salto]
    B --> RADIO
    A -. observação .-> M[Métricas e logs]
    TR -. saltos recebidos .-> M
    R -. leitura pelo observador .-> M
```

O diagrama mostra responsabilidades, não objetos compartilhados entre nós. Cada peer possui sua própria instância do serviço e dos três stores. As setas de observação não permitem que métricas controlem encaminhamento ou aplicação.

### 6.2. Módulos principais

| Módulo | Responsabilidade |
| --- | --- |
| `src/main.py` | Argumentos, construção do cenário, handlers, execução e relatório |
| `src/uav.py` | Composição dos protocolos e seleção dos PSPeers |
| `src/core_circle.py` | Movimento circular com centro fixo e plano temporal local |
| `src/satellite.py`, `dock_mixin.py` | Ciclo de coleta/contato e mecanismos legados de docking |
| `src/pubsub/models.py` | Publicações, assinaturas, regiões e envelopes serializáveis |
| `topic_store.py` | Histórico por tópico, isolamento de payload e deduplicação |
| `subscription_store.py` | Assinaturas por cliente/tópico e predicado de elegibilidade |
| `consumption_store.py` | Consulta das não lidas e registro de consumo |
| `pspeer_service.py`, `pspeer_mixin.py` | Serviço do peer, versões e responsabilidade por entrega |
| `adapter.py` | API dos clientes, tratamento das operações e ledger de recebimento |
| `transport.py` | IDs de transporte, limite de hops, encaminhamento e recepção |
| `mesh_routing.py` | Estado de enlaces, BFS, caminhos completos e escolha de peer |
| `satellite_client.py` | Integração Pub/Sub com a janela de contato do satélite |
| `sensor_publications.py`, `core_publications.py` | Produção de publicações a partir de sensores e do core |
| `dynamic_subscriptions.py` | Geração reproduzível de tópicos e filtros de assinatura |
| `radio.py` | Limite uniforme de 30 m e falhas temporárias |
| `events.py`, `utils/common/logging_config.py` | Eventos estruturados e apresentação dos logs |
| `utils/metrics/pubsub.py`, `metrics_observer.py` | Agregação, exportação e observação da recuperação |

### 6.3. Modelos e envelopes

`Publication` contém `message_id`, `topic`, `origin_id`, `origin_region`, `created_at` e `payload`. `Subscription` contém `subscriber_id`, `topic` e `accepted_regions`. As regiões válidas são N, S, E, W e C.

| Operação | Finalidade |
| --- | --- |
| SUBSCRIBE | Criar ou atualizar filtro de um assinante |
| PUBLISH | Submeter uma publicação ao peer selecionado |
| FETCH | Consultar histórico não lido, transportando recibos e opcionalmente o filtro atual |
| DELIVER | Entregar uma publicação por push ou um lote de histórico |
| SYNC | Difundir alterações versionadas de assinaturas |
| REPLICATE | Difundir uma publicação para os demais peers |

Os envelopes endereçados circulam dentro de `pubsub_core`, com ID de transporte, origem, destino, contador de saltos e próximo salto. SYNC e REPLICATE usam tipos externos próprios. As dataclasses são declaradas congeladas, mas isso não torna o payload profundamente imutável; o isolamento do histórico depende também das cópias realizadas pelo store.

### 6.4. Fluxos de publicação e retomada

Na publicação, o cliente registra a tentativa e envia PUBLISH ao peer selecionado. O peer armazena a publicação inédita, difunde a réplica e solicita DELIVER para assinantes elegíveis sob sua responsabilidade. O destino valida o peer, o tópico, o filtro e a ausência de duplicata antes de invocar a aplicação.

Na retomada, o cliente reapresenta suas assinaturas e executa FETCH com os IDs já recebidos. O peer aplica o filtro corrente, incorpora os recibos e retorna o histórico elegível restante. Um DELIVER pode conter várias publicações, fato relevante para interpretar a métrica de hops.

Quando uma entrega endereçada fica sem rota utilizável, o transporte pode reter DELIVER no buffer SwCore sob chaves `pubsub-buffer:*`. Essas entradas são excluídas da serialização de dados legados de docking. Atualizações de rota e conexão provocam nova tentativa de encaminhamento. A retirada do buffer significa submissão, não confirmação de recebimento.

### 6.5. Rotas e escolha de PSPeer

Cada nó anuncia sua conectividade a cada 0,25 s. Cada par origem/sequência é retransmitido uma vez. SYNC/REPLICATE também são retransmitidos, mas usam identificação e limite de saltos próprios. A BFS local produz caminhos completos em `_mesh_rt`; a interface `_rt` de satélites é preservada e enriquecida com caminhos.

“Mais próximo” significa menor número de saltos, com desempate por ID. Para satélites, a escolha ocorre através do nó de docking selecionado, sem otimização entre todos os contatos físicos possíveis. Desconexões versionadas impedem a reutilização indevida de anúncios antigos de contato.

### 6.6. Configuração observada na consolidação

| Parâmetro | Valor no código inspecionado |
| --- | --- |
| Duração | 300 segundos simulados |
| `REAL_TIME` | 100,0 |
| Ativação padrão | `PUBSUB_ENABLED = True` |
| UAVs | 9 no core e 4 satélites |
| Altitude de voo | 15 m |
| Raio do core | 29,25 m |
| Rotação | 6 graus/s |
| Alcance de todas as comunicações | até 30 m |
| Limite de saltos de SYNC/REPLICATE | 8 |
| Distância externa dos satélites | 90 m do centro |
| Slots PSPeer | 0, 3 e 6 |
| Geração dos sensores | A cada 4 s |
| Publicações do core / assinaturas | A cada 5 s |
| Anúncio / validade de rotas | 0,25 s / 0,75 s |
| Falhas | A cada 30 s, duração de 1 s |
| Limite de hops Pub/Sub | 8 |
| Sementes configuradas de sensores, Pub/Sub e falhas | 2056, com geradores separados |
| Nível de log | INFO |

O registro histórico da auditoria menciona `REAL_TIME=10.0`; o valor atual é 100.0. Essa diferença é explicitada para não apresentar a configuração de hoje como reprodução literal da avaliação arquivada. Os tempos das métricas são tempos simulados.

## 7. Logs e observabilidade

### 7.1. Significado dos eventos

| Marcador | O que permite observar |
| --- | --- |
| `PSPEER_INITIALIZED` | Criação do serviço em um nó e slot |
| `PSPEER_SELECTED`, `PSPEER_UNAVAILABLE` | Escolha de peer ou ausência de rota para atendimento |
| `MESSAGE_QUEUED` | Lote de sensor convertido em publicação pendente |
| `PUBLICATION_SUBMISSION` | Resultado da tentativa de submissão ao peer |
| `MESSAGE_STORED` | Publicação original armazenada no peer |
| `PUBLICATION_BROADCAST`, `REPLICA_STORED` | Envio de réplica e armazenamento no receptor |
| `SUBSCRIPTION_REQUEST`, `SUBSCRIPTION_PROCESSED` | Solicitação e processamento de assinatura |
| `SUBSCRIPTION_BROADCAST`, `SUBSCRIPTION_SYNC` | Difusão e aplicação de alterações de assinatura |
| `HISTORY_RESPONSE`, `HISTORY_RECEIVED` | Submissão de resposta e recepção de histórico vazio quando aplicável |
| `MESSAGE_RECEIVED` | Recebimento efetivo de publicação após callback da aplicação |
| `CONTACT_STARTED`, `MESSAGE_BUFFERED` | Início do contato e retenção temporária de entrega |
| `NODE_UNAVAILABLE` e eventos de retorno | Janela de interrupção do rádio |
| `PUBSUB METRICS` | Resumo final das medidas da execução |

É essencial distinguir `submitted`, `stored` e `received`: são observações de fases diferentes. Um log de broadcast tampouco comprova que todos os peers receberam a mensagem.

### 7.2. Dados estruturados e níveis

`events.py` constrói registros com `event`, `node`, `time` e campos específicos, como ID da publicação, tópico, região, origem, peer, filtros e modalidade push/histórico. A versão atual apresenta texto legível em INFO e conserva os dados em `record.pubsub_event` e `record.pubsub_event_json`. O conteúdo completo do payload não é incluído nesses eventos.

Detalhes de encaminhamento (`PUBSUB hop`), tabelas, descartes e diagnósticos permanecem em DEBUG. O coletor de métricas não depende de ler texto de log: continua coletando e exportando mesmo quando INFO está desativado.

`LEITURA_LOG.md` comenta uma sequência histórica com IDs 14, 17 e 20 para os peers. Esses números são exemplos daquela execução, não constantes arquiteturais. Os arquivos `verification-*.log` citados nos registros são artefatos locais ignorados pelo Git; sua presença não é garantida em uma nova cópia do repositório.

## 8. Testes automatizados e validação

### 8.1. Níveis de teste

| Grupo | Cobertura principal | Exemplos de arquivos em `tests/` |
| --- | --- | --- |
| Estrutura e base | Importação, isolamento da cópia, contratos de docking/SwCore | `test_project_structure.py`, `test_architecture_contracts.py` |
| Domínio local | Validação, serialização, histórico, filtros e consumo | `test_pubsub_models.py`, `test_topic_store.py`, `test_subscription_store.py`, `test_consumption_store.py` |
| Serviço distribuído | Versões, propriedade de assinatura, replicação e regressões | `test_pspeer_service.py`, `test_subscription_sync.py`, `test_pubsub_replication.py` |
| Transporte e clientes | Rádio real, múltiplos saltos, duplicatas, perda, push e reconexão | `test_pubsub_transport.py`, `test_pubsub_adapter.py`, `test_pubsub_push.py`, `test_pubsub_reconnection.py` |
| Geração e identidade | Paridade, coleta, sementes, filtros dinâmicos e composição | `test_sensor_identity.py`, `test_sensor_publications.py`, `test_core_publications.py`, `test_dynamic_subscriptions.py` |
| Topologia e falhas | Partida, círculo, rotas, bloqueio de rádio e desvio | `test_satellite_start.py`, `test_circle_topology.py`, `test_mesh_routing.py`, `test_radio_outages.py` |
| Observabilidade | Níveis, handlers, métricas, percentis e estado vazio | `test_logging_config.py`, `test_swcore_logging.py`, `test_pubsub_metrics.py` |

O runner `run_pubsub_tests.py` executa o subconjunto local de modelos/serviços e verifica que ele não importe GrADyS-SIM. Essa contagem é subconjunto da suíte geral, não deve ser somada a ela.

### 8.2. Cenários funcionais da especificação

| Cenário | Evidência funcional |
| --- | --- |
| TF01 — Um assinante elegível | Entrega pelo adaptador e pelo rádio |
| TF02 — Vários assinantes | Seleção de destinatários e entrega individual |
| TF03 — Filtro incompatível | Predicado de elegibilidade e validação no cliente |
| TF04 — Publicação pelo core | Gerador do core integrado à entrega |
| TF05 — Assinatura pelo core | Assinatura dinâmica e consulta de histórico |
| TF06 — Retorno após consumo | Ledger, recibos, troca de peer, perdas e somente não lidas |

Os testes de reconexão cobrem, entre outros pontos, perda de entrega, perda de relatório de recebimento, remoção de buffer sem consumo e falha de callback. Os testes de hops distinguem chegada ao destino de simples transmissão intermediária.

### 8.3. Auditoria integrada

`tests/check_integrated_scenario.py` executa o cenário real por 300 segundos simulados, em contexto acelerado de testes. Ele observa protocolos e eventos, sem injetar assinaturas ou publicações artificiais no cenário padrão.

As verificações incluem igualdade dos históricos e assinaturas dos três peers; presença de T1/T2 e das cinco regiões; compatibilidade dos filtros; ausência de entregas duplicadas; correspondência entre logs e ledger; consultas históricas; múltiplos ciclos de contato; caminhos sem ciclos; seleção de peer por saltos; falhas com candidatos e duração válidos; e consistência entre contagem de recebimentos e JSON das métricas.

Uma aprovação integrada é evidência para aquele cenário e configuração. Ela não demonstra convergência sob qualquer padrão de perda, todas as sementes ou todos os atrasos possíveis.

### 8.4. Evolução da validação

| Marco | Resultado documentado |
| --- | --- |
| Preparação | 4 testes; simulação SwCore de 300 s concluída |
| Etapa 17 — Reconexão | 121 testes gerais e 48 locais, estes incluídos nos gerais |
| Etapa 18 — Sensores | 126 testes |
| Etapa 19 — Coletas publicadas | 132 testes |
| Etapa 20 — Publicações do core | 138 testes |
| Etapas 21–22 | 146 testes; subconjunto local de 49 |
| Revisão v2 | Progressão de 149 para 153, 158, 160 e 165 testes |
| Extensão de hops | 167 testes aprovados na suíte completa |

O resultado mais recente foi obtido com `python -B -m unittest discover -s tests`, executado a partir de `tarefa2`, após a inclusão de hops. A geração deste relatório não acrescentou testes nem repetiu essa execução.

## 9. Métricas: definições e interpretação

O coletor `PubSubMetrics` é isolado por execução mediante contexto. As distribuições exportam quantidade, média, p95 e p99; percentis usam a posição de ordem `ceil(p × n)`. Sem amostras, a apresentação usa `N/A` e o JSON usa `null`, sem produzir NaN.

### 9.1. Taxa de entrega de mensagens — MDR

Cada ID de publicação é registrado na primeira tentativa, mesmo que a submissão falhe. Seja `E(m)` o conjunto de assinantes elegíveis acumulados para a publicação e `D(m)` o conjunto que efetivamente a recebeu:

```text
MDR (%) = 100 × publicações com E(m) não vazio e E(m) contido em D(m)
                / publicações com E(m) não vazio
```

A elegibilidade considera assinaturas compatíveis na publicação e pedidos posteriores de histórico. Uma mudança posterior de filtro não remove uma obrigação já acumulada. Publicações sem assinantes são excluídas do denominador e contadas separadamente. O corte é o final da execução.

Essa é uma medida estrita de entrega a todos os destinatários esperados, não a proporção de unicast bem-sucedidos nem a fração de assinantes individualmente atendidos.

### 9.2. Entrega fora de ordem

O coletor compara a ordem de primeira publicação com a maior ordem já recebida no fluxo `(assinante, publicador, tópico)`. Uma chegada anterior ao maior índice já observado conta como fora de ordem. Duplicatas não criam novas amostras.

```text
Fora de ordem (%) = 100 × recebimentos fora de ordem / recebimentos únicos
```

O histórico é incluído. Portanto, receber uma mensagem antiga após uma nova pode aumentar a taxa sem representar corrupção do conteúdo. A implementação mede ordem de publicação por fluxo; não reconstrói causalidade global entre publicadores diferentes.

### 9.3. Latência de notificação

```text
Latência = instante do primeiro recebimento de aplicação
           − instante da primeira tentativa de publicação
```

A unidade é segundo simulado e a amostra corresponde a um par publicação/assinante. O período de coleta do sensor anterior à primeira tentativa de publicação não entra nessa medida. Repetir a submissão não reinicia o relógio. Entregas históricas podem produzir latências elevadas.

### 9.4. Recuperação após indisponibilidade

O observador amostra o estado a cada 0,05 s. Para uma falha, conserva os pares peer/assinante cujo caminho anteriormente alcançável atravessava o nó afetado como relay. A recuperação completa exige caminhos livres de nós indisponíveis e igualdade dos estados de assinaturas e versões entre os peers.

```text
Tempo de recuperação = instante observado de recuperação completa − início da falha
```

O JSON distingue recuperação somente da rota, recuperação completa, falhas sem caminhos afetados e falhas ainda sem recuperação no corte. O observador pode consultar o simulador para avaliar o resultado; os protocolos não recebem esses dados. A métrica não equivale a uma sonda com confirmação fim a fim, e sua resolução é limitada pela amostragem.

### 9.5. Número de hops

```text
Hops médios = soma dos contadores de saltos dos pacotes endereçados recebidos
              / número desses pacotes
```

A amostra é um **pacote de transporte Pub/Sub recebido no destino**, incluindo requisições de controle e envelopes de dados. Entregas locais têm zero saltos. Duplicatas de transporte, pacotes que não chegam ao destino e broadcasts SYNC/REPLICATE são excluídos. Uma nova tentativa com novo ID de transporte conta como outra mensagem.

A métrica é registrada antes do tratamento pela aplicação; não comprova que todas as publicações do envelope foram aceitas pelo assinante. Um DELIVER com várias publicações continua sendo uma única amostra. Ela também não soma automaticamente os trechos publicador→peer, replicação e peer→assinante. Portanto, **não deve ser apresentada como número de saltos ponta a ponta por publicação**.

O relatório INFO mostra a média e a quantidade; `transport_hops` no JSON inclui também p95 e p99. A avaliação v2 arquivada é anterior a essa extensão e não contém um valor de hops para aquela execução.

### 9.6. Métricas legadas

`utils/metrics/stats.py` permanece responsável por uploads e entregas do tráfego legado entre satélites, latência, saltos e estatísticas de docking. Seus registros não são intercambiáveis com os de Pub/Sub. Misturar os dois coletores produziria denominadores e interpretações incorretos.

## 10. Resultados registrados

Os resultados históricos desta seção e os experimentos de duração de 27/11/2026 antecedem o limite uniforme de 30 m. Eles não medem a nova propagação de SYNC/REPLICATE. O mapeamento da revisão e sua validação estão em `docs/impactos-range-30m.txt`; as novas métricas devem permanecer separadas das séries anteriores. A métrica `transport_hops` continua restrita a pacotes endereçados e não contabiliza o custo dos floods.

### 10.1. Cenário integrado da etapa 22 — histórico anterior à v2

O registro dessa etapa informa 1.211 publicações replicadas, 26 assinaturas iguais nos três peers, 14.749 pares assinante/publicação recebidos sem repetição e 7.044 recebimentos históricos. Os satélites N/E/S completaram 13 ciclos e W completou 14.

Esses valores eram contagens diagnósticas da integração na topologia anterior. Não representam a avaliação final com círculo e falhas, nem devem ser combinados com os números a seguir.

### 10.2. Avaliação de referência v2

Fonte: `docs/avaliacao-v2.json`, complementada por `docs/auditoria-v2.txt`. Execução de 300 segundos simulados; médias e percentis foram preservados a partir do INFO com três casas decimais.

| Indicador | Resultado |
| --- | --- |
| Tentativas únicas de publicação | 1.210 |
| Publicações presentes nas réplicas | 1.200 |
| Publicações entregues a todos os elegíveis | 715 |
| MDR | 59,091% — 715/1.210 |
| Recebimentos de aplicação | 14.346 |
| Recebimentos históricos | 7.220 |
| Recebimentos fora de ordem | 4.725 |
| Taxa fora de ordem | 32,936% |
| Latência média / p95 / p99 | 13,158 / 63,360 / 108,190 s |
| Recuperação média / p95 / p99 | 0,794 / 0,800 / 0,800 s |
| Recuperações concluídas | 9 |
| Recuperações pendentes | 0 |
| Resolução da observação de recuperação | 0,05 s |
| Ciclos completos por satélite | 14 |
| Testes na auditoria v2 | 165 |
| Hops médios dessa execução | Não registrados; implementação posterior |

A diferença entre 1.210 tentativas e 1.200 publicações replicadas demonstra por que o denominador da MDR não pode ser reconstruído apenas a partir dos stores finais. A MDR também exige sucesso para todos os assinantes elegíveis, de modo que 715 publicações completamente entregues podem coexistir com milhares de recebimentos individuais.

Histórico e mudanças de filtro ajudam a interpretar a cauda de latência e a entrega fora de ordem. Os dados não isolam quantitativamente a contribuição de cada mecanismo. A recuperação média abaixo de um segundo é consistente com desvio durante a indisponibilidade, mas a comprovação específica desse comportamento também depende dos testes de rotas alternativas.

Os requisitos admitem perda e não definem uma meta mínima de MDR. Assim, a taxa observada deve ser reportada como resultado do cenário, sem ser ocultada nem apresentada como garantia universal de desempenho. Nove recuperações correspondem às janelas observáveis completas da execução; uma eventual falha no instante final não dispõe de janela posterior de avaliação.

## 11. Como executar e localizar os resultados

Os comandos abaixo partem da pasta `tarefa2`, com Python e dependências disponíveis. O ambiente virtual documentado pode ser usado substituindo `python` por `../.venv/Scripts/python.exe`.

```powershell
# Suíte completa
python -B -m unittest discover -s tests

# Subconjunto de domínio independente do simulador
python -B tests/run_pubsub_tests.py

# Simulação Pub/Sub sem visualização
python -B -m src.main --pubsub --no-viz

# Auditoria integrada de 300 segundos simulados
python -B tests/check_integrated_scenario.py
```

Uma execução Pub/Sub concluída imprime cinco linhas `[PUBSUB METRICS]`: MDR, fora de ordem, latência, hops e recuperação. Também grava `.cache/pubsub-metrics.json`, relativo ao diretório de execução. O arquivo é sobrescrito em execuções posteriores, inclusive por verificações que invoquem o cenário; não deve ser tratado como arquivo histórico permanente.

Para comparar experimentos, devem ser preservados separadamente o JSON, a configuração, as sementes, a versão do código e o log correspondente. A referência v2 já possui um resumo preservado em `docs/avaliacao-v2.json`; ele foi mantido sem acrescentar valores de hops que não foram medidos naquela execução.

## 12. Limitações e estado de conclusão

A implementação cobre os requisitos funcionais e de avaliação descritos na auditoria, com as interpretações explícitas sobre falhas de nós comuns, proximidade por saltos e topologia circular. A extensão de hops foi validada pela suíte automatizada, elevando o total para 167 testes.

Permanecem limites concretos:

- SYNC e REPLICATE podem se perder; não há consenso, failover de PSPeers ou garantia de recomposição de toda réplica sob perdas arbitrárias.
- Submissão ao rádio não confirma entrega. Publicações do core não dispõem de retry geral, e publicações de sensores removidas após submissão podem se perder nos saltos seguintes.
- Consumo é aprendido por cada peer nas consultas, sem estado global instantâneo; o ledger do cliente não oferece persistência após reinício.
- Histórico, recibos e conjuntos de deduplicação crescem ao longo da execução, sem política geral de compactação documentada.
- A ordenação de eventos simultâneos limita afirmações de reprodutibilidade numérica absoluta e equivalência ao tráfego legado.
- Recuperação mede estados observados de rotas e assinaturas, não confirmação ativa de entrega.
- Hops mede pacotes endereçados recebidos, não custo total de rádio nem caminho completo de cada publicação.
- A avaliação preservada é uma execução de referência; não constitui varredura estatística de sementes, carga, densidade ou modelos de perda.
- A validação documentada é principalmente automatizada e sem visualização; não equivale a uma auditoria visual completa da interface do simulador.

O resultado entregue é uma camada Pub/Sub com estado distribuído entre três peers, comunicação pelo rádio simulado, integração com satélites intermitentes, encaminhamento em malha, falhas temporárias e observabilidade verificável. Os documentos de referência, testes e definições acima permitem distinguir o comportamento implementado, os resultados efetivamente medidos e as garantias que o projeto não pretende oferecer.
