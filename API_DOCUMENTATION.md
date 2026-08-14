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
      "status": "0000603-15.2026.5.05.0611",
      "partes": "Sirleis Santos Santana x Empresa XYZ Ltda",
      "ultima_movimentacao": "Juntada de Petição",
      "resumo": "Processo: 0000603-15.2026.5.05.0611 | Partes: Sirleis Santos Santana..."
    }
  ]
}
```

---

### 4. `GET /buscar` - Executar Busca via Query Parameters (URL)
Endpoint `GET` para simplificar testes no navegador e integração com sistemas legados.

- **Método**: `GET`
- **Exemplo de Chamada**:
  `GET http://localhost:8000/buscar?nome=Sirleis%20Santos%20Santana`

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
| **`200 OK`** | Sucesso | Requisição processada com sucesso e busca concluída. |
| **`400 Bad Request`** | Parâmetros Inválidos | Nenhum termo de busca foi fornecido na requisição. |
| **`500 Internal Server Error`** | Erro Interno | Falha durante a navegação Playwright ou elemento não encontrado na página. |

---

## 📝 Importação no Postman / Insomnia

Para importar os endpoints no **Postman**:
1. Abra o Postman e clique em **Import**.
2. Selecione o arquivo [`swagger.yaml`](file:///c:/Users/geniu/OneDrive/Documentos/juridiq_boot/swagger.yaml) localizado no diretório do projeto.
3. O Postman gerará automaticamente a collection com todas as rotas e schemas documentados!
