import logging
from typing import Optional, Dict, Any, List
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn

from bot import JuridiqBot

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("JuridiqAPI")

tags_metadata = [
    {
        "name": "Geral",
        "description": "Endpoints de boas-vindas, informações do serviço e links para documentação interativa.",
    },
    {
        "name": "Bot & Navegador",
        "description": "Endpoints de monitoramento de saúde do Playwright e estado da sessão.",
    },
    {
        "name": "Busca de Processos",
        "description": "Endpoints HTTP GET e POST para consultar processos judiciais por Nome, Número, Responsável, Código, Tribunal ou Parceiro.",
    },
]

app = FastAPI(
    title="Juridiq Bot REST API",
    description="""
# ⚖️ Juridiq Bot REST API - Swagger / OpenAPI Documentation

API HTTP de Automação e Busca de Processos no portal **Juridiq**.

## 🚀 Funcionalidades Principais
- **Busca por Múltiplos Filtros**: Pesquise por Número do Processo, Nome da Parte, Responsável, Código, Tribunal ou Parceiro.
- **Automação de Navegador (Playwright)**: Utiliza sessão persistente com suporte a modo visível ou headless.
- **Interface Interativa Swagger UI**: Explore os endpoints e teste as requisições em tempo real através do `/docs`.

## 📌 Documentação Interativa
- **Swagger UI**: [`/docs`](/docs)
- **ReDoc**: [`/redoc`](/redoc)
- **OpenAPI Schema (JSON)**: [`/openapi.json`](/openapi.json)
    """,
    version="1.0.0",
    openapi_tags=tags_metadata,
    docs_url="/docs",
    redoc_url="/redoc"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# SCHEMAS DE REQUISIÇÃO E RESPOSTA (PYDANTIC)
# ==========================================

class SearchRequest(BaseModel):
    numero_processo: Optional[str] = Field(None, json_schema_extra={"example": "0000603-15.2026.5.05.0611"}, description="Número do processo judicial")
    nome: Optional[str] = Field(None, json_schema_extra={"example": "Sirleis Santos Santana"}, description="Nome da parte no filtro de Parte")
    responsavel: Optional[str] = Field(None, json_schema_extra={"example": "Denice Pinheiro"}, description="Nome do responsável cadastrado")
    codigo: Optional[str] = Field(None, json_schema_extra={"example": "12345"}, description="Código interno do processo")
    tribunal: Optional[str] = Field(None, json_schema_extra={"example": "TJBA"}, description="Nome ou sigla do tribunal")
    parceiro: Optional[str] = Field(None, json_schema_extra={"example": "Nome do Parceiro"}, description="Nome do parceiro associado")
    termo: Optional[str] = Field(None, json_schema_extra={"example": "Sirleis Santos Santana"}, description="Termo de busca geral")
    query: Optional[str] = Field(None, json_schema_extra={"example": "Sirleis Santos Santana"}, description="Query de busca genérica")
    headless: Optional[bool] = Field(default=False, description="Exibir janela do navegador visível (False = visível na tela, True = oculta)")
    force_login: Optional[bool] = Field(default=False, description="Forçar renovação da sessão de login")


class ProcessoItem(BaseModel):
    status: Optional[str] = Field(None, description="Status ou identificação extraída do processo", json_schema_extra={"example": "0000603-15.2026.5.05.0611"})
    partes: Optional[str] = Field(None, description="Nome das partes envolvidas ou detalhes do polo", json_schema_extra={"example": "Sirleis Santos Santana x Empresa Exemplo S.A."})
    ultima_movimentacao: Optional[str] = Field(None, description="Última movimentação ou partes", json_schema_extra={"example": "Juntada de Petição de Manifestação"})
    resumo: Optional[str] = Field(None, description="Resumo tabular consolidado com dados do processo", json_schema_extra={"example": "Processo: 0000603-15.2026.5.05.0611 | Partes: Sirleis Santos Santana"})


class SearchResponse(BaseModel):
    success: bool = Field(..., description="Indica se a busca foi realizada com sucesso", json_schema_extra={"example": True})
    query: str = Field(..., description="Termo utilizado para executar a busca", json_schema_extra={"example": "Sirleis Santos Santana"})
    tipo_busca: str = Field(..., description="Tipo de filtro selecionado ou detectado ('parte', 'responsavel', 'codigo', 'tribunal', 'parceiro', 'autodetect')", json_schema_extra={"example": "parte"})
    total_encontrados: int = Field(..., description="Quantidade total de processos encontrados na tabela", json_schema_extra={"example": 1})
    processos: List[ProcessoItem] = Field(..., description="Lista dos processos encontrados")


class StatusResponse(BaseModel):
    status: str = Field(..., description="Status de saúde da API", json_schema_extra={"example": "ok"})
    browser_active: bool = Field(..., description="Indica se a instância do navegador Playwright está ativa", json_schema_extra={"example": True})
    current_url: Optional[str] = Field(None, description="URL ativa na aba aberta do navegador", json_schema_extra={"example": "https://dashboard.juridiq.com.br/law-suits"})


class RootResponse(BaseModel):
    status: str = Field(..., json_schema_extra={"example": "online"})
    service: str = Field(..., json_schema_extra={"example": "Juridiq Bot API"})
    docs_url: str = Field(..., json_schema_extra={"example": "/docs"})
    usage_example: Dict[str, Any] = Field(..., description="Exemplos práticos de chamadas HTTP para os endpoints da API")


class ErrorResponse(BaseModel):
    detail: str = Field(..., description="Descrição detalhada da falha ou erro ocorrido", json_schema_extra={"example": "Forneça pelo menos um parâmetro válido para busca."})


# ==========================================
# ENDPOINTS DA API
# ==========================================

@app.get(
    "/",
    response_model=RootResponse,
    summary="Página Inicial da API",
    description="Retorna o status geral do serviço REST e referências para a documentação Swagger.",
    tags=["Geral"]
)
def read_root():
    return {
        "status": "online",
        "service": "Juridiq Bot API",
        "docs_url": "/docs",
        "usage_example": {
            "POST /buscar (por Nome)": {"nome": "Sirleis Santos Santana"},
            "POST /buscar (por Responsável)": {"responsavel": "Denice Pinheiro"},
            "POST /buscar (por Número)": {"numero_processo": "0000603-15.2026.5.05.0611"},
            "GET /buscar": "/buscar?nome=Sirleis%20Santos%20Santana"
        }
    }


@app.get(
    "/status",
    response_model=StatusResponse,
    summary="Verificar Saúde do Bot e Navegador",
    description="Informa se o bot Playwright está em execução com sessão ativa e qual a URL atual no navegador.",
    tags=["Bot & Navegador"]
)
def check_status():
    bot = JuridiqBot.get_instance()
    is_active = bot.page is not None and not bot.page.is_closed()
    return {
        "status": "ok",
        "browser_active": is_active,
        "current_url": bot.page.url if is_active else None
    }


@app.post(
    "/buscar",
    response_model=SearchResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Parâmetro de busca inválido ou ausente"},
        500: {"model": ErrorResponse, "description": "Erro interno ao executar automação no bot"}
    },
    summary="Buscar Processos por Termo (POST JSON)",
    description="""
Recebe um termo de busca no corpo JSON da requisição (Número de Processo, Nome da Parte, Responsável, Código, Tribunal ou Parceiro).

- Seleciona o filtro correspondente na interface do Juridiq.
- Digita o termo no campo de pesquisa e aciona o botão de busca.
- Retorna todos os processos judiciais resultantes encontrados na página.
    """,
    tags=["Busca de Processos"]
)
def buscar_processo_post(payload: SearchRequest):
    tipo_busca = None
    termo_final = None

    if payload.responsavel and payload.responsavel.strip():
        tipo_busca = "responsavel"
        termo_final = payload.responsavel.strip()
    elif payload.nome and payload.nome.strip():
        tipo_busca = "parte"
        termo_final = payload.nome.strip()
    elif payload.codigo and payload.codigo.strip():
        tipo_busca = "codigo"
        termo_final = payload.codigo.strip()
    elif payload.tribunal and payload.tribunal.strip():
        tipo_busca = "tribunal"
        termo_final = payload.tribunal.strip()
    elif payload.parceiro and payload.parceiro.strip():
        tipo_busca = "parceiro"
        termo_final = payload.parceiro.strip()
    else:
        termo_final = payload.numero_processo or payload.termo or payload.query

    if not termo_final or not termo_final.strip():
        raise HTTPException(
            status_code=400,
            detail="Forneça pelo menos um parâmetro válido para busca ('numero_processo', 'nome', 'responsavel', 'codigo', 'tribunal', 'parceiro')."
        )

    termo_final = termo_final.strip()
    try:
        logger.info(f"Requisição HTTP POST recebida: '{termo_final}' (Tipo: {tipo_busca or 'Autodetectar'})")
        bot = JuridiqBot.get_instance()
        resultados = bot.buscar_processo(numero_busca=termo_final, headless=payload.headless, tipo_busca=tipo_busca)

        return {
            "success": True,
            "query": termo_final,
            "tipo_busca": tipo_busca or "autodetect",
            "total_encontrados": len(resultados),
            "processos": resultados
        }
    except Exception as e:
        logger.error(f"Erro ao processar busca via API: {e}")
        raise HTTPException(status_code=500, detail=f"Erro interno no bot: {str(e)}")


@app.get(
    "/buscar",
    response_model=SearchResponse,
    responses={
        400: {"model": ErrorResponse, "description": "Parâmetro de busca inválido ou ausente"},
        500: {"model": ErrorResponse, "description": "Erro interno ao executar automação no bot"}
    },
    summary="Buscar Processos por Termo (GET Query Params)",
    description="""
Endpoint HTTP GET alternativo para efetuar buscas enviando parâmetros via Query String na URL.

### Exemplos:
- `/buscar?nome=Sirleis%20Santos%20Santana`
- `/buscar?numero=0000603-15.2026.5.05.0611`
- `/buscar?responsavel=Denice%20Pinheiro`
- `/buscar?tribunal=TJBA`
    """,
    tags=["Busca de Processos"]
)
def buscar_processo_get(
    numero: Optional[str] = Query(None, description="Número do processo judicial"),
    nome: Optional[str] = Query(None, description="Nome da parte no filtro de Parte"),
    responsavel: Optional[str] = Query(None, description="Nome do responsável cadastrado"),
    codigo: Optional[str] = Query(None, description="Código interno do processo"),
    tribunal: Optional[str] = Query(None, description="Nome ou sigla do tribunal"),
    parceiro: Optional[str] = Query(None, description="Nome do parceiro associado"),
    termo: Optional[str] = Query(None, description="Termo de busca geral"),
    query: Optional[str] = Query(None, description="Query de busca genérica"),
    headless: bool = Query(False, description="Exibir janela visível (False por padrão)")
):
    req = SearchRequest(
        numero_processo=numero, nome=nome, responsavel=responsavel,
        codigo=codigo, tribunal=tribunal, parceiro=parceiro,
        termo=termo, query=query, headless=headless
    )
    return buscar_processo_post(req)


def start_server(host: str = "0.0.0.0", port: int = 8000):
    """Inicia o servidor Uvicorn da API REST."""
    logger.info(f"Iniciando servidor de API REST em http://{host}:{port}...")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start_server()
