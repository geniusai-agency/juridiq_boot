# 📘 Documentação da API REST Juridiq Bot (Swagger / OpenAPI 3.0)

Documentação oficial da **API REST HTTP do Juridiq Bot**, desenvolvida em **FastAPI** e integrada com **Swagger UI**.

---

## 📌 Visão Geral

A API REST do Juridiq Bot permite integrar a automação do robô em qualquer aplicação externa (Websites, Sistemas Internos, Webhooks, N8N, Postman). Ela executa buscas automatizadas no sistema Juridiq mantendo o navegador visível ou em modo headless e retorna a lista de processos judiciais formatada em JSON.

### 🌟 Principais Recursos:
- **Interface Swagger UI Interativa**: Teste requisições diretamente pelo navegador em `http://localhost:8000/docs`.
- **Interface ReDoc**: Visualização alternativa da documentação em `http://localhost:8000/redoc`.
- **Arquivo de Especificação OpenAPI (YAML/JSON)**: Disponível no repositório ([swagger.yaml](file:///c:/Users/geniu/OneDrive/Documentos/juridiq_boot/swagger.yaml)) para importação no Postman, Insomnia ou Swagger Editor.
- **Suporte a Múltiplos Filtros**: Busca por **Número do Processo**, **Nome da Parte**, **Responsável**, **Código**, **Tribunal** e **Parceiro**.
- **Extrato de Processo para IA**: `/abrir` faz busca → abertura → extração numa chamada só, devolvendo JSON estruturado (partes, tribunal, classe, valor da causa, timeline completa de andamentos) e um Markdown pronto para o prompt de um LLM.

---

## 🚀 Como Iniciar o Servidor API

### 1. Iniciar via `main.py`
```bash
python main.py --server --port 8000
```

### 2. Iniciar via Uvicorn Direto
```bash
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```

Após iniciar, o servidor estará disponível em `http://localhost:8000`.

---

## 🌐 Endpoints do Swagger UI

| Interface | URL | Descrição |
| :--- | :--- | :--- |
| **Swagger UI Interativo** | [`http://localhost:8000/docs`](http://localhost:8000/docs) | Interface visual completa para testar requisições em tempo real |
| **ReDoc** | [`http://localhost:8000/redoc`](http://localhost:8000/redoc) | Documentação técnica em formato de guia limpo |
| **OpenAPI Schema (JSON)** | [`http://localhost:8000/openapi.json`](http://localhost:8000/openapi.json) | Especificação OpenAPI 3.0 em JSON |
| **OpenAPI Specification (YAML)** | [`swagger.yaml`](file:///c:/Users/geniu/OneDrive/Documentos/juridiq_boot/swagger.yaml) | Arquivo YAML offline para Postman e ferramentas CI/CD |

---

## 🛠️ Especificação Técnica dos Endpoints

### 1. `GET /` - Página Inicial da API
Retorna informações gerais do serviço e atalhos para os exemplos de uso.

- **Método**: `GET`
- **Exemplo de Resposta (200 OK)**:
```json
{
  "status": "online",
  "service": "Juridiq Bot API",
  "docs_url": "/docs",
  "usage_example": {
    "POST /buscar (por Nome)": { "nome": "Sirleis Santos Santana" },
    "POST /buscar (por Responsável)": { "responsavel": "Denice Pinheiro" },
    "POST /buscar (por Número)": { "numero_processo": "0000603-15.2026.5.05.0611" },
    "GET /buscar": "/buscar?nome=Sirleis%20Santos%20Santana"
  }
}
```

---

### 2. `GET /status` - Verificação de Saúde do Bot
Verifica se a instância do navegador Playwright está ativa e qual página está aberta.

- **Método**: `GET`
- **Exemplo de Resposta (200 OK)**:
```json
{
  "status": "ok",
  "browser_active": true,
  "current_url": "https://dashboard.juridiq.com.br/law-suits"
}
```

---

### 3. `POST /buscar` - Executar Busca de Processos (JSON Payload)
Executa a busca por um termo específico utilizando o filtro adequado.

- **Método**: `POST`
- **Header**: `Content-Type: application/json`

#### 📥 Corpo da Requisição (`SearchRequest` Schema):
| Campo | Tipo | Obrigatório | Exemplo | Descrição |
| :--- | :--- | :--- | :--- | :--- |
| `nome` | string | Não* | `"Sirleis Santos Santana"` | Nome da parte no filtro de Parte |
| `numero_processo` | string | Não* | `"0000603-15.2026.5.05.0611"` | Número do processo |
| `responsavel` | string | Não* | `"Denice Pinheiro"` | Nome do responsável |
| `codigo` | string | Não* | `"12345"` | Código interno do processo |
| `tribunal` | string | Não* | `"TJBA"` | Nome/Sigla do tribunal |
| `parceiro` | string | Não* | `"Nome do Parceiro"` | Nome do parceiro |
| `termo` | string | Não* | `"Sirleis Santos Santana"` | Termo de busca genérico |
| `headless` | boolean | Não | `false` | `false` = janela visível na tela; `true` = oculta |

> *\* Ao menos um dos parâmetros de busca deve ser fornecido.*

#### 📤 Exemplo de Resposta de Sucesso (`200 OK`):
```json
{
  "success": true,
  "query": "Sirleis Santos Santana",
  "tipo_busca": "parte",
  "total_encontrados": 1,
  "processos": [
    {
      "index": "1",
      "numero_processo": "1016074-12.2026.4.01.3307",
      "grau": "1º Grau",
      "partes": "Marcos Vinicius da R... X União Federal",
      "ultima_movimentacao": "14/08/2026",
      "status": "Ativo",
      "responsaveis": "LELIS ADVOCACIA",
      "etiquetas": "-",
      "monitoramento": "Processo validado e atualmente sob monitoramento ativo no sistema",
      "resumo": "Processo: 1016074-12.2026.4.01.3307 | Grau: 1º Grau | Partes: ... | Status: Ativo"
    }
  ]
}
```

#### 🧭 Como as colunas são lidas

As colunas vêm do **cabeçalho** da tabela (`Partes`, `Número do Processo`,
`Última Movimentação`, `Responsáveis`, `Status`, `Etiquetas`), não de posições
fixas — a grade do Juridiq tem colunas vazias de seleção e de ações no meio, e
o mapeamento por índice trocava os campos entre si.

| Campo | Origem |
| --- | --- |
| `numero_processo` | Coluna "Número do Processo", já sem o grau |
| `grau` | Extraído da mesma célula (`1º Grau - 1016074-12...`) |
| `responsaveis` | Nome completo do `aria-label`, não as iniciais do avatar ("LA") |
| `status` | Texto da coluna, ou o `aria-label` "Status do processo: X" |
| `monitoramento` | Selo de monitoramento da linha |
| `resumo` | Concatenação rotulada dos campos preenchidos |

Colunas que só aparecem com certos filtros (`tribunal`, `codigo`, `valor_causa`,
`cliente`, `parceiro`) são capturadas automaticamente quando visíveis. Os nomes
das partes vêm **abreviados pela própria interface** ("Marcos Vinicius da R...");
para o nome completo, abra o processo com `/abrir`.

---

### 4. `GET /buscar` - Executar Busca via Query Parameters (URL)
Endpoint `GET` para simplificar testes no navegador e integração com sistemas legados.

- **Método**: `GET`
- **Exemplo de Chamada**:
  `GET http://localhost:8000/buscar?nome=Sirleis%20Santos%20Santana`

---

### 5. `POST /abrir` - Abrir Processo na Tela e Retornar Todos os Dados

Fluxo completo em uma única chamada: **buscar → abrir a tela de detalhe → extrair tudo**.

1. Inicializa (ou reaproveita) o navegador Playwright.
2. Pesquisa o número no painel de processos.
3. Localiza a **linha correta** da tabela pelo número (com fallback por dígitos) e abre o detalhe.
4. Confirma que a tela carregou de verdade — espera a barra de abas e a timeline,
   em vez de um `sleep` fixo.
5. Expande "N partes envolvidas", captura o HTML e devolve o extrato.

#### 📥 Corpo da Requisição (`AbrirRequest`):

```json
{
  "numero_processo": "1016074-12.2026.4.01.3307",
  "extrato": true,
  "max_andamentos": 0,
  "expandir_partes": true,
  "headless": false,
  "salvar_html": null
}
```

| Campo | Tipo | Padrão | Descrição |
| --- | --- | --- | --- |
| `numero_processo` / `numero` / `termo` | string | — | Número CNJ a buscar e abrir |
| `extrato` | bool | `true` | `false` apenas abre a tela, sem extrair |
| `max_andamentos` | int | `0` | Limite de andamentos no Markdown (`0` = todos) |
| `expandir_partes` | bool | `true` | Clica em "partes envolvidas" para capturar nomes/CPF/OAB |
| `headless` | bool | `false` | Executa o navegador oculto |
| `force_login` | bool | `false` | Força renovação da sessão |
| `salvar_html` | string | `null` | Caminho para salvar o HTML capturado |

#### 📤 Resposta (`AbrirResponse`):

```json
{
  "success": true,
  "etapa": "extracao",
  "message": "Processo '1016074-12.2026.4.01.3307' aberto e extraído com sucesso (14 andamento(s)).",
  "numero_processo": "1016074-12.2026.4.01.3307",
  "browser_active": true,
  "current_url": "https://dashboard.juridiq.com.br/law-suits",
  "total_encontrados": 1,
  "resultados_busca": [{ "index": "1", "numero_processo": "...", "partes": "..." }],
  "dados": { "processo": { "...": "..." }, "andamentos": { "...": "..." }, "abas": [], "avisos": [] },
  "extrato_texto": "# Processo 1016074-12.2026.4.01.3307\n..."
}
```

O campo `etapa` diz até onde o fluxo chegou quando algo falha — `busca`
(nada encontrado), `abertura` (tela não confirmada) ou `extracao` (sucesso).
Nesses casos `success` vem `false` e `erro` traz o motivo, com HTTP `200`
(o `500` fica reservado para falha de infraestrutura do navegador).

---

### 6. `GET /abrir` - Mesmo Fluxo via Query Parameters

```
GET /abrir?numero=1016074-12.2026.4.01.3307
GET /abrir?numero=1016074-12.2026.4.01.3307&max_andamentos=10
GET /abrir?numero=1016074-12.2026.4.01.3307&extrato=false
```

---

### 7. `POST /processo/extrato` - Extrato Completo do Processo para IA

Busca o processo, abre a tela de detalhe e devolve **todos os dados relevantes** em duas
representações complementares: `dados` (JSON estruturado) e `extrato_texto` (Markdown
pronto para o prompt de um LLM).

#### 📥 Corpo da Requisição (`ExtratoRequest`):

```json
{
  "numero_processo": "1016074-12.2026.4.01.3307",
  "max_andamentos": 0,
  "somente_texto": false,
  "headless": false
}
```

| Campo | Tipo | Descrição |
| --- | --- | --- |
| `numero_processo` | string | Número CNJ a buscar e abrir |
| `max_andamentos` | int | Limite de andamentos no Markdown (`0` = todos) |
| `somente_texto` | bool | Retorna apenas o Markdown, sem o JSON |
| `headless` | bool | Executa o navegador oculto |

#### 📤 Estrutura da Resposta (`200 OK`):

```json
{
  "dados": {
    "sucesso": true,
    "fonte": { "sistema": "Juridiq", "tela": "Detalhe do processo" },
    "processo": {
      "numero_cnj": "1016074-12.2026.4.01.3307",
      "identificador_unico": "aa8f05f6",
      "status": "Processo Ativo",
      "grau_principal": "1º Grau",
      "monitoramento": { "ativo": true, "descricao": "..." },
      "polo_ativo": "Marcos Vinicius da Rocha Bezerra",
      "polo_passivo": "União Federal",
      "assunto": "Devolução de contribuições previdenciárias pagas além do teto",
      "classe_judicial": { "descricao": "Procedimento do juizado especial cível", "codigo": "436" },
      "tribunal": "Tribunal Regional Federal da 1ª Região",
      "total_partes": 2,
      "valor_causa": { "texto": "R$ 2.276,09", "valor": 2276.09, "moeda": "BRL" }
    },
    "abas": [{ "id": "movements", "titulo": "Andamentos", "ativa": true, "carregada": true }],
    "andamentos": {
      "total": 14,
      "primeiro_iso": "2026-07-10",
      "ultimo_iso": "2026-08-14",
      "manuais": 2,
      "do_tribunal": 12,
      "itens": [
        {
          "ordem": 1,
          "data": "14/08/2026",
          "datahora_iso": "2026-08-14T13:44:00",
          "instancia": "1º Grau",
          "conteudo": "MONITORAMENTO REALIZADO\nANDAMENTO ENVIADO PARA ANÁLISE",
          "origem": "Manual",
          "criado_por": "Ana Luísa Araújo",
          "somente_interno": true
        }
      ]
    },
    "avisos": ["Abas não renderizadas no HTML capturado: Publicações, Financeiro, ..."]
  },
  "extrato_texto": "# Processo 1016074-12.2026.4.01.3307\n\n## Identificação\n..."
}
```

---

### 8. `GET /processo/extrato` - Extrato via Query Parameters

`GET http://localhost:8000/processo/extrato?numero=1016074-12.2026.4.01.3307&somente_texto=true`

---

### 9. `POST /processo/extrato-atual` - Extrato da Tela Já Aberta

Não navega: apenas lê o HTML da aba ativa no navegador e gera o extrato.
Responde `409` se não houver página ativa.

---

### 10. `POST /parse/processo` - Parsear HTML Offline

Recebe o HTML bruto da tela de processo (`page.content()`) e devolve o extrato,
sem abrir o navegador — útil para reprocessar páginas salvas em `pages/`.

```json
{ "html": "<html>...</html>", "max_andamentos": 20, "somente_texto": false }
```

> 💡 O mesmo parser está disponível offline pelo CLI:
> `python extrair_processo.py pages/processo_open.html --print`

---

## 💻 Exemplos Práticos de Chamada

### 1. Usando cURL (Terminal / Bash)

#### Buscar por Nome (POST):
```bash
curl -X 'POST' \
  'http://localhost:8000/buscar' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "nome": "Sirleis Santos Santana",
  "headless": false
}'
```

#### Buscar por Número do Processo (POST):
```bash
curl -X 'POST' \
  'http://localhost:8000/buscar' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "numero_processo": "0000603-15.2026.5.05.0611"
}'
```

#### Abrir o processo e receber todos os dados (POST):
```bash
curl -X 'POST' \
  'http://localhost:8000/abrir' \
  -H 'Content-Type: application/json' \
  -d '{
  "numero_processo": "1016074-12.2026.4.01.3307"
}'
```

---

### 2. Usando Python (`requests`)

```python
import requests

url = "http://localhost:8000/buscar"
payload = {
    "nome": "Sirleis Santos Santana",
    "headless": False
}

response = requests.post(url, json=payload)
data = response.json()

print(f"Total encontrados: {data['total_encontrados']}")
for processo in data["processos"]:
    print(processo)
```

#### Abrir um processo e mandar o extrato para uma IA:

```python
import requests

r = requests.post("http://localhost:8000/abrir", json={
    "numero_processo": "1016074-12.2026.4.01.3307",
    "max_andamentos": 20,
})
data = r.json()

if not data["success"]:
    raise RuntimeError(f"Falhou na etapa '{data['etapa']}': {data['erro']}")

proc = data["dados"]["processo"]
print(proc["numero_cnj"], "|", proc["status"], "|", proc["valor_causa"]["valor"])

for mov in data["dados"]["andamentos"]["itens"][:5]:
    print(mov["datahora_iso"], "-", mov["conteudo"])

# Contexto pronto para o prompt do LLM
contexto = data["extrato_texto"]
```

---

### 3. Usando JavaScript (`fetch`)

```javascript
fetch('http://localhost:8000/buscar', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json'
  },
  body: JSON.stringify({
    nome: 'Sirleis Santos Santana',
    headless: false
  })
})
  .then(response => response.json())
  .then(data => console.log(data))
  .catch(error => console.error('Erro:', error));
```

---

## ⚠️ Códigos de Resposta HTTP e Tratamento de Erros

| Código HTTP | Significado | Causa Comum |
| :--- | :--- | :--- |
| **`200 OK`** | Sucesso | Requisição processada. Em `/abrir`, verifique também `success` e `etapa` no corpo. |
| **`400 Bad Request`** | Parâmetros Inválidos | Nenhum termo de busca fornecido, ou campo `html` vazio nos parsers. |
| **`409 Conflict`** | Sem Tela Ativa | `/processo/extrato-atual` chamado sem nenhum processo aberto no navegador. |
| **`500 Internal Server Error`** | Erro Interno | Falha na navegação Playwright ou elemento não encontrado na página. |
| **`502 Bad Gateway`** | Extração Falhou | `/processo/extrato` não conseguiu abrir a tela do processo. |

> Em `/abrir`, falha de **fluxo** (processo não encontrado, tela não confirmada)
> volta `200` com `success: false` + `etapa` + `erro`. O `500` fica reservado
> para falha de infraestrutura do navegador.

---

## 🧪 Testes Automatizados

O arquivo `test_api.py` valida o contrato dos endpoints e sai com código != 0
em caso de falha.

```bash
python test_api.py                              # offline + rápido (sem navegador)
python test_api.py --offline                    # só os parsers, nem precisa do servidor
python test_api.py --full                       # inclui os testes que abrem o Chromium
python test_api.py "1016074-12.2026.4.01.3307"  # posicional: já implica --full
python test_api.py --verbose                    # imprime os JSONs completos
```

| Grupo | Precisa de servidor | Precisa de navegador |
| :--- | :---: | :---: |
| `offline` | não | não |
| `rapido` | sim | não |
| `full` | sim | sim (e sessão válida no Juridiq) |

---

## 🔄 Regenerando a Especificação OpenAPI

`swagger.yaml` e `swagger.json` são **gerados** a partir do app FastAPI — não
edite à mão. Depois de mexer em qualquer endpoint ou schema:

```bash
python gerar_swagger.py
```

A fonte da verdade em tempo de execução continua sendo `/openapi.json`.

---

## 📝 Importação no Postman / Insomnia

Para importar os endpoints no **Postman**:
1. Abra o Postman e clique em **Import**.
2. Selecione o arquivo [`swagger.yaml`](file:///c:/Users/geniu/OneDrive/Documentos/juridiq_boot/swagger.yaml) localizado no diretório do projeto.
3. O Postman gerará automaticamente a collection com todas as rotas e schemas documentados!
