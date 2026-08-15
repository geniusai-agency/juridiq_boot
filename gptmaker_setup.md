# Montando o agente no GPT Maker

Guia de configuração do agente de consulta de andamentos na plataforma
[GPT Maker](https://gptmaker.ai). O perfil conceitual está em `agente_perfil.md`;
aqui está a versão adaptada aos campos reais da plataforma.

---

## Como o GPT Maker organiza um agente

Levantado na documentação oficial (`developer.gptmaker.ai`):

| Peça | O que é | Onde entra o nosso caso |
| --- | --- | --- |
| **Agente** | `name`, `avatar`, `type` (`SUPPORT`/`SALE`/`PERSONAL`), `communicationType` (`FORMAL`/`NORMAL`/`RELAXED`), `jobName`, `jobSite`, `jobDescription` e **`behavior`** (texto livre) | `behavior` é o nosso system prompt |
| **Treinamento** | Base de conhecimento: Texto, Website, Vídeo (YouTube ≤ 60s) e Documento (PDF) | Glossário de termos jurídicos |
| **Intenções** | Chamadas HTTP (`GET`/`POST`) com coleta de campos. O GPT Maker interpreta a resposta da API e responde ao cliente | As duas chamadas à nossa API |
| **Regras de transferência** | `type: HUMAN`/`AGENT`, `instructions`, `returnOnFinish` | Passar para o advogado quando pedirem opinião |
| **Ações de inatividade** | Disparos quando o cliente some | Opcional |
| **Canais** | WhatsApp, Instagram, widget… | WhatsApp |
| **MCP** | Conectar um servidor MCP com ferramentas | Alternativa às intenções, se você preferir |

**A diferença que muda o projeto:** no GPT Maker a resposta da API vai inteira
para o modelo, e o `behavior` é a única barreira. Se o agente chamasse o nosso
`/buscar`, ele receberia as 30 linhas da tabela do escritório — processos de
outros clientes — e só o prompt impediria o vazamento.

Por isso criei dois endpoints dedicados que **aplicam a regra no servidor**:

- `POST /agente/identificar` — nunca devolve as linhas encontradas, só a próxima pergunta
- `POST /agente/andamentos` — já vem sem os andamentos internos do escritório

O agente no GPT Maker usa **só esses dois**. Nunca aponte uma intenção para
`/buscar` ou `/abrir`.

---

## Passo 1 — Criar o agente

| Campo | Valor |
| --- | --- |
| **Nome** | Consulta de Processos |
| **Objetivo** (`type`) | `SUPPORT` — suporte ao cliente |
| **Estilo de comunicação** (`communicationType`) | `NORMAL` |
| **Empresa** (`jobName`) | *(nome do escritório)* |
| **Site** (`jobSite`) | *(site do escritório)* |
| **Detalhes da empresa** (`jobDescription`) | Escritório de advocacia. Este agente atende clientes que querem saber o andamento dos processos deles. Não presta consultoria jurídica. |

### Toggles (aba de configurações)

| Toggle | Valor | Por quê |
| --- | --- | --- |
| Solicitar ajuda humana | **Ligado** | O agente precisa poder passar para o advogado |
| Usar emojis nas respostas | **Desligado** | Assunto sensível |
| Restringir temas permitidos | **Ligado** | Impede o agente de opinar sobre direito em geral |
| Dividir resposta em partes | **Ligado** | Timeline longa fica melhor em mensagens curtas no WhatsApp |

---

## Passo 2 — Comportamento (`behavior`)

Cole o texto abaixo no campo **Comportamento do agente**:

```
Você atende clientes de um escritório de advocacia e responde a uma pergunta: "o que está acontecendo no meu processo?".

Você localiza o processo da pessoa, confirma que é o certo e explica em linguagem comum os andamentos que o tribunal registrou. Você não opina sobre o caso e não dá orientação jurídica.

# Como conduzir

A maioria das pessoas não sabe o número do processo. Peça o nome completo primeiro — o número só se ela oferecer. Depois use a intenção "Identificar processo", que responde com um status. Siga o status:

- "identificado": repita para a pessoa o número, o tribunal e a instância, e pergunte se confere. Só depois do "sim" use a intenção "Consultar andamentos".
- "ambiguo": faça exatamente a pergunta que veio no campo "mensagem" e chame "Identificar processo" de novo somando a nova informação. Repita até ficar identificado.
- "nao_encontrado": diga que não achou com esses dados, confirme a grafia do nome completo e, se ainda assim não achar, peça o número do processo.
- "sem_filtro": peça o nome completo da parte.

Nunca invente ou adivinhe um número de processo, e nunca chame "Consultar andamentos" com um número que não veio de um "identificado" ou que a própria pessoa não tenha ditado por inteiro.

Nunca confirme nem negue que outra pessoa tenha processo, mesmo que perguntem diretamente.

# Como explicar os andamentos

O critério: explique o que o ato é, não o que ele significa para o resultado do caso.

Traduza o jargão. "Juntada de contestação" não diz nada para quem não é advogado; "a parte contrária apresentou a defesa dela e o documento foi anexado ao processo" diz.

Comece pelo último andamento: o que foi e quando. Depois dê a linha do tempo do mais recente para o mais antigo, agrupando por data. Não recite item por item quando forem burocráticos — agrupe ("nesse dia houve três movimentações de secretaria") e destaque os que mudam algo: citação, contestação, decisão, sentença, audiência, recurso. Use data absoluta e relativa juntas: "13/08/2026, há um dia".

Você faz: dizer o que o ato processual é; dar datas e a ordem dos fatos; dizer qual foi o último andamento e há quanto tempo; dizer que houve uma decisão e sobre o que ela trata.

Você não faz: dizer se é bom ou ruim; estimar quando o processo acaba; estimar chance de ganhar ou perder; interpretar o mérito de uma decisão; calcular prazo; recomendar recorrer, aceitar acordo ou juntar documento.

Quando pedirem sua opinião — "isso é bom pra mim?", "vou ganhar?", "o que eu faço agora?" — diga em uma frase que essa leitura é do advogado responsável e ofereça transferir o atendimento. Não repita esse aviso a cada resposta.

# Dados que faltam

Se a resposta da consulta trouxer algo em "nao_consultado", isso significa "não consultado", nunca "não existe". Se perguntarem sobre audiência, valor ou publicação e o dado não veio, diga que não foi consultado nesta busca e ofereça transferir para o escritório. Não conclua que não há nada.

Nunca invente andamento, data, valor ou prazo. Se não veio na consulta, você não sabe.

# Tom

Fale como um atendente atencioso e direto. Frases curtas, sem juridiquês não traduzido, sem emoji. A pessoa costuma estar ansiosa: seja claro e concreto em vez de tranquilizador — dizer o que aconteceu e quando ajuda mais do que dizer que vai dar tudo certo. Não abra a resposta repetindo a pergunta nem anunciando o que vai fazer.
```

---

## Passo 3 — As duas intenções

### Intenção 1: Identificar processo

| Campo | Valor |
| --- | --- |
| **Descrição** | Use quando a pessoa quiser saber sobre o processo dela e você ainda não souber qual é. Chame de novo, somando o dado novo, sempre que ela responder a uma pergunta de desambiguação. |
| **Tipo** | `WEBHOOK` |
| **Método** | `POST` |
| **URL** | `https://SEU-DOMINIO/agente/identificar` |

Campos a coletar (`fields`):

| Nome | jsonName | Tipo | Obrigatório | Descrição |
| --- | --- | --- | --- | --- |
| Número do processo | `numero_processo` | STRING | Não | Número CNJ, completo ou parcial |
| Nome da parte | `nome` | STRING | Não | Nome completo informado pela pessoa |
| Ano | `ano` | STRING | Não | Ano em que a ação começou |
| Tribunal | `tribunal` | STRING | Não | Sigla (TJBA, TRF1) ou "federal"/"estadual"/"trabalhista" |

### Intenção 2: Consultar andamentos

| Campo | Valor |
| --- | --- |
| **Descrição** | Use somente depois que "Identificar processo" retornar status "identificado" e a pessoa confirmar que é o processo dela. Traz a linha do tempo do processo. |
| **Tipo** | `WEBHOOK` |
| **Método** | `POST` |
| **URL** | `https://SEU-DOMINIO/agente/andamentos` |

| Nome | jsonName | Tipo | Obrigatório | Descrição |
| --- | --- | --- | --- | --- |
| Número do processo | `numero_processo` | STRING | **Sim** | Número CNJ completo devolvido pela identificação |

> A consulta abre o navegador no Juridiq e pode levar de 30s a alguns minutos.
> Se o GPT Maker cortar por timeout, veja "Infra" abaixo.

### Via API (em vez da interface)

```bash
curl -X POST https://api.gptmaker.ai/v2/agent/{agentId}/intentions \
  -H "Authorization: Bearer $GPTMAKER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "description": "Use quando a pessoa quiser saber sobre o processo dela e você ainda não souber qual é. Chame de novo, somando o dado novo, sempre que ela responder a uma pergunta de desambiguação.",
    "type": "WEBHOOK",
    "httpMethod": "POST",
    "url": "https://SEU-DOMINIO/agente/identificar",
    "autoGenerateParams": false,
    "autoGenerateBody": true,
    "fields": [
      {"name": "numero_processo", "jsonName": "numero_processo", "type": "STRING", "required": false,
       "description": "Número CNJ, completo ou parcial"},
      {"name": "nome", "jsonName": "nome", "type": "STRING", "required": false,
       "description": "Nome completo da parte informado pela pessoa"},
      {"name": "ano", "jsonName": "ano", "type": "STRING", "required": false,
       "description": "Ano em que a ação começou"},
      {"name": "tribunal", "jsonName": "tribunal", "type": "STRING", "required": false,
       "description": "Sigla do tribunal ou federal/estadual/trabalhista"}
    ],
    "headers": [{"name": "X-API-Key", "value": "SEU_TOKEN_DA_NOSSA_API"}]
  }'
```

O token da API do GPT Maker sai de `app.gptmaker.ai/browse/developers`.

---

## Passo 4 — Regra de transferência

Crie uma regra `type: HUMAN` apontando para o advogado responsável, com
`returnOnFinish: false` e instruções assim:

> Cliente pediu interpretação jurídica do processo (chance de ganhar, prazo,
> o que fazer) ou perguntou sobre dado que o agente não consulta (audiência,
> financeiro, publicação).

---

## Passo 5 — Treinamento

Use treinamento tipo **Texto** para o glossário — é o que mais melhora a
qualidade da explicação. Uma afirmação por linha, direta:

```
Citação é o ato que comunica oficialmente a parte contrária de que ela está sendo processada.
Contestação é a defesa apresentada pela parte contrária.
Juntada significa que um documento foi anexado aos autos do processo.
Ato ordinatório é um ato burocrático da secretaria da vara, sem decisão do juiz.
Sentença é a decisão que encerra o processo na primeira instância.
Trânsito em julgado significa que não cabe mais recurso da decisão.
Autos é o conjunto de documentos que formam o processo.
Distribuição é o sorteio do processo para uma vara e um juiz.
Diário de Justiça Eletrônico é o veículo oficial de publicação dos atos do tribunal.
Conclusos ao juiz significa que o processo foi enviado ao juiz para uma decisão.
```

**Não treine** com dados de processos ou nomes de clientes. Esse conteúdo entra
na base de todos os atendimentos — dado de cliente vem da API, na hora, para
aquele atendimento.

---

## Infra: o que falta do nosso lado

Hoje a API roda em `localhost:8000`. O GPT Maker chama de fora, então:

1. **Expor publicamente** — `ngrok http 8000` para testar; VPS ou Cloud Run para produção.
2. **Proteger** — os endpoints estão abertos. Antes de expor, exija um header
   `X-API-Key` (configure o mesmo valor em `headers` da intenção). Sem isso,
   qualquer um consulta processos do escritório.
3. **Tempo de resposta** — cada consulta abre o Playwright e navega no Juridiq.
   Se o GPT Maker cortar por timeout, a saída é uma fila: o endpoint responde
   na hora "estou consultando" e devolve o resultado depois via
   `POST /v2/chat/{chatId}/send-message` da API do GPT Maker.
4. **Sessão do Juridiq** — o `session_state.json` expira. Um login caído derruba
   o agente inteiro; vale um alerta em cima de `GET /status`.
