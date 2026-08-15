import logging
from typing import Optional, Dict, Any, List
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import uvicorn

from bot import JuridiqBot
from scraper import (
    parse_movements_json,
    parse_publications_json,
    parse_lawsuit_detail,
    build_lawsuit_ai_extract,
    remover_andamentos_internos,
    decodificar_cnj,
)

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
    {
        "name": "Extrato para IA",
        "description": "Extração completa dos dados da tela de um processo aberto, em JSON estruturado + texto Markdown pronto para o prompt de um LLM.",
    },
    {
        "name": "Agente (GPT Maker)",
        "description": (
            "Endpoints enxutos para agentes no-code (GPT Maker, n8n, Typebot). "
            "Diferente de /buscar e /abrir, estes NUNCA devolvem dados de processos de terceiros "
            "nem andamentos internos — a regra de privacidade é aplicada no servidor, não no prompt."
        ),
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


class AbrirRequest(BaseModel):
    numero_processo: Optional[str] = Field(None, json_schema_extra={"example": "1016074-12.2026.4.01.3307"}, description="Número do processo a ser pesquisado e aberto na tela")
    numero: Optional[str] = Field(None, json_schema_extra={"example": "1016074-12.2026.4.01.3307"}, description="Número do processo (parâmetro alternativo)")
    termo: Optional[str] = Field(None, description="Termo de busca geral")
    headless: Optional[bool] = Field(default=False, description="Exibir janela do navegador visível (False = visível na tela, True = oculta)")
    force_login: Optional[bool] = Field(default=False, description="Forçar renovação da sessão de login")
    extrato: bool = Field(default=True, description="Extrair todos os dados do processo aberto (JSON + texto para IA)")
    max_andamentos: int = Field(default=0, description="Limite de andamentos no texto Markdown (0 = todos)")
    expandir_partes: bool = Field(default=True, description="Clicar em 'partes envolvidas' para capturar nomes e documentos das partes")
    salvar_html: Optional[str] = Field(default=None, json_schema_extra={"example": "pages/processo_open.html"}, description="Caminho opcional para salvar o HTML capturado da tela")


class AbrirResponse(BaseModel):
    success: bool = Field(..., description="Indica se o processo foi aberto (e extraído, quando solicitado)")
    message: str = Field(..., description="Descrição do resultado do fluxo")
    etapa: Optional[str] = Field(None, description="Etapa alcançada: 'busca', 'abertura' ou 'extracao'")
    numero_processo: Optional[str] = Field(None, description="Número pesquisado")
    browser_active: bool = Field(..., description="Se o navegador continua aberto")
    current_url: Optional[str] = Field(None, description="URL da tela aberta")
    total_encontrados: int = Field(0, description="Quantidade de linhas retornadas pela busca")
    resultados_busca: List[Dict[str, Any]] = Field(default_factory=list, description="Linhas brutas da tabela de resultados")
    dados: Optional[Dict[str, Any]] = Field(None, description="Extrato estruturado do processo aberto")
    extrato_texto: Optional[str] = Field(None, description="Extrato em Markdown, pronto para o prompt de um LLM")
    erro: Optional[str] = Field(None, description="Motivo da falha, quando o fluxo não se completa")


class ExtratoRequest(BaseModel):
    numero_processo: Optional[str] = Field(None, json_schema_extra={"example": "1016074-12.2026.4.01.3307"}, description="Número CNJ do processo a ser buscado, aberto e extraído")
    max_andamentos: int = Field(default=0, description="Limite de andamentos no texto Markdown (0 = todos)")
    somente_texto: bool = Field(default=False, description="Retornar apenas o texto Markdown do extrato, sem o JSON estruturado")
    headless: Optional[bool] = Field(default=False, description="Executar o navegador oculto")


class ExtratoHtmlRequest(BaseModel):
    html: str = Field(..., description="HTML bruto da página de detalhe do processo (page.content() do Playwright)")
    max_andamentos: int = Field(default=0, description="Limite de andamentos no texto Markdown (0 = todos)")
    somente_texto: bool = Field(default=False, description="Retornar apenas o texto Markdown do extrato")


class ProcessoItem(BaseModel):
    index: Optional[str] = Field(None, description="Posição da linha na tabela de resultados", json_schema_extra={"example": "1"})
    numero_processo: Optional[str] = Field(None, description="Número CNJ extraído da coluna 'Número do Processo'", json_schema_extra={"example": "1016074-12.2026.4.01.3307"})
    grau: Optional[str] = Field(None, description="Instância exibida junto ao número", json_schema_extra={"example": "1º Grau"})
    partes: Optional[str] = Field(None, description="Partes envolvidas (texto da coluna 'Partes', abreviado pela interface)", json_schema_extra={"example": "Marcos Vinicius da R... X União Federal"})
    ultima_movimentacao: Optional[str] = Field(None, description="Conteúdo da coluna 'Última Movimentação'", json_schema_extra={"example": "14/08/2026"})
    status: Optional[str] = Field(None, description="Situação do processo", json_schema_extra={"example": "Ativo"})
    responsaveis: Optional[str] = Field(None, description="Responsável pelo processo (nome completo, resolvido a partir das iniciais do avatar)", json_schema_extra={"example": "LELIS ADVOCACIA"})
    etiquetas: Optional[str] = Field(None, description="Etiquetas aplicadas à linha", json_schema_extra={"example": "-"})
    tribunal: Optional[str] = Field(None, description="Tribunal, quando a coluna estiver visível na grade")
    codigo: Optional[str] = Field(None, description="Código interno, quando a coluna estiver visível na grade")
    valor_causa: Optional[str] = Field(None, description="Valor da causa, quando a coluna estiver visível na grade")
    monitoramento: Optional[str] = Field(None, description="Selo de monitoramento da linha", json_schema_extra={"example": "Processo validado e atualmente sob monitoramento ativo no sistema"})
    resumo: Optional[str] = Field(None, description="Resumo rotulado consolidado da linha", json_schema_extra={"example": "Processo: 1016074-12.2026.4.01.3307 | Grau: 1º Grau | Partes: Marcos Vinicius da R... X União Federal"})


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
            "GET /buscar": "/buscar?nome=Sirleis%20Santos%20Santana",
            "POST /abrir (abre e extrai tudo)": {"numero_processo": "1016074-12.2026.4.01.3307"},
            "GET /abrir": "/abrir?numero=1016074-12.2026.4.01.3307",
            "POST /processo/extrato (só o texto para IA)": {
                "numero_processo": "1016074-12.2026.4.01.3307",
                "somente_texto": True
            },
            "POST /parse/processo (HTML salvo, sem navegador)": {"html": "<html>...</html>"}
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
    "/abrir",
    response_model=AbrirResponse,
    response_model_exclude_none=True,
    summary="Abrir Processo na Tela e Retornar Todos os Dados (POST JSON)",
    description="""
Fluxo completo em uma chamada:

1. Inicializa/reaproveita o navegador Playwright.
2. Pesquisa o número do processo no painel de processos.
3. Localiza a **linha correta** na tabela e abre a tela de detalhe.
4. Confirma que o detalhe carregou (barra de abas), expande as partes envolvidas
   e captura o HTML.
5. Retorna o **extrato completo**: `dados` (JSON estruturado) e `extrato_texto`
   (Markdown pronto para o prompt de um LLM), além das linhas brutas da busca.

Envie `extrato: false` para apenas abrir a tela sem extrair.
    """,
    tags=["Bot & Navegador"]
)
def abrir_navegador_post(payload: AbrirRequest):
    try:
        termo = payload.numero_processo or payload.numero or payload.termo
        bot = JuridiqBot.get_instance()
        page = bot.ensure_page_open(headless=payload.headless, force_refresh=payload.force_login)

        if not termo or not termo.strip():
            return {
                "success": True,
                "message": "Navegador visível inicializado e mantido aberto!",
                "browser_active": True,
                "current_url": page.url,
                "total_encontrados": 0,
            }

        termo = termo.strip()
        logger.info(f"Abrindo e pesquisando o processo '{termo}' na janela visível...")

        # Fluxo sem extração: apenas busca e abre a tela.
        if not payload.extrato:
            resultados = bot.buscar_processo(numero_busca=termo, headless=payload.headless)
            aberto = bot.abrir_detalhes_processo(numero_processo=termo)
            return {
                "success": aberto,
                "etapa": "abertura" if aberto else "busca",
                "message": (
                    f"Processo '{termo}' aberto na tela." if aberto
                    else f"Processo '{termo}' pesquisado, mas a tela de detalhe não foi confirmada."
                ),
                "numero_processo": termo,
                "browser_active": True,
                "current_url": page.url,
                "total_encontrados": len(resultados),
                "resultados_busca": resultados,
            }

        # Fluxo completo: busca -> abre -> extrai.
        resultado = bot.abrir_e_extrair_processo(
            numero_processo=termo,
            headless=bool(payload.headless),
            max_andamentos=payload.max_andamentos,
            expandir_partes=payload.expandir_partes,
            salvar_html=payload.salvar_html,
        )

        if not resultado.get("sucesso"):
            return {
                "success": False,
                "etapa": resultado.get("etapa"),
                "message": f"Não foi possível concluir a abertura do processo '{termo}'.",
                "numero_processo": termo,
                "browser_active": True,
                "current_url": resultado.get("url") or page.url,
                "total_encontrados": resultado.get("total_encontrados", 0),
                "resultados_busca": resultado.get("resultados_busca", []),
                "erro": resultado.get("erro"),
            }

        dados = resultado.get("dados", {})
        total_andamentos = (dados.get("andamentos") or {}).get("total", 0)

        return {
            "success": True,
            "etapa": "extracao",
            "message": (
                f"Processo '{termo}' aberto e extraído com sucesso "
                f"({total_andamentos} andamento(s))."
            ),
            "numero_processo": termo,
            "browser_active": True,
            "current_url": resultado.get("url") or page.url,
            "total_encontrados": resultado.get("total_encontrados", 0),
            "resultados_busca": resultado.get("resultados_busca", []),
            "dados": dados,
            "extrato_texto": resultado.get("extrato_texto"),
        }
    except Exception as e:
        logger.error(f"Erro ao abrir navegador via API: {e}")
        raise HTTPException(status_code=500, detail=f"Erro ao abrir navegador: {str(e)}")


@app.get(
    "/abrir",
    response_model=AbrirResponse,
    response_model_exclude_none=True,
    summary="Abrir Processo na Tela e Retornar Todos os Dados (GET Query String)",
    description="""
Versão GET de `/abrir`, com o mesmo fluxo completo (buscar → abrir → extrair).

Exemplos:
- `/abrir?numero=1016074-12.2026.4.01.3307`
- `/abrir?numero=1016074-12.2026.4.01.3307&max_andamentos=10`
- `/abrir?numero=1016074-12.2026.4.01.3307&extrato=false` (só abre a tela)
    """,
    tags=["Bot & Navegador"]
)
def abrir_navegador_get(
    numero_processo: Optional[str] = Query(None, description="Número do processo a ser pesquisado e aberto na tela"),
    numero: Optional[str] = Query(None, description="Número do processo (parâmetro alternativo)"),
    termo: Optional[str] = Query(None, description="Termo de busca geral"),
    headless: bool = Query(False, description="Exibir janela visível (False por padrão)"),
    force_login: bool = Query(False, description="Forçar novo login"),
    extrato: bool = Query(True, description="Extrair todos os dados do processo aberto"),
    max_andamentos: int = Query(0, description="Limite de andamentos no texto Markdown (0 = todos)"),
    expandir_partes: bool = Query(True, description="Capturar nomes e documentos das partes envolvidas"),
    salvar_html: Optional[str] = Query(None, description="Caminho opcional para salvar o HTML capturado")
):
    req = AbrirRequest(
        numero_processo=numero_processo,
        numero=numero,
        termo=termo,
        headless=headless,
        force_login=force_login,
        extrato=extrato,
        max_andamentos=max_andamentos,
        expandir_partes=expandir_partes,
        salvar_html=salvar_html
    )
    return abrir_navegador_post(req)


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

    import re
    if payload.numero_processo and payload.numero_processo.strip():
        tipo_busca = "processo"
        termo_final = payload.numero_processo.strip()
    elif payload.responsavel and payload.responsavel.strip():
        tipo_busca = "responsavel"
        termo_final = payload.responsavel.strip()
    elif payload.nome and payload.nome.strip():
        val = payload.nome.strip()
        digits = re.sub(r'\D', '', val)
        if len(digits) >= 8 or "-" in val or "." in val:
            logger.info(f"Termo '{val}' enviado no campo 'nome' possui formato de número de processo. Ajustando tipo_busca para 'processo'.")
            tipo_busca = "processo"
        else:
            tipo_busca = "parte"
        termo_final = val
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
        termo_final = payload.termo or payload.query
        if termo_final:
            val = termo_final.strip()
            digits = re.sub(r'\D', '', val)
            if len(digits) >= 8 or "-" in val or "." in val:
                tipo_busca = "processo"
            else:
                tipo_busca = "parte"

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


@app.post(
    "/parse/publicacoes",
    summary="Parsear JSON de Publicações / Alertas",
    description="Recebe o payload bruto de publicações/DJEN do Juridiq e retorna os dados limpos e estruturados.",
    tags=["Parsers & Utilitários"]
)
def parse_publicacoes_endpoint(payload: Dict[str, Any]):
    return parse_publications_json(payload)


@app.post(
    "/parse/movimentacoes",
    summary="Parsear JSON de Movimentações",
    description="Recebe a lista bruta de movimentações do Juridiq e retorna os andamentos limpos sem tags HTML.",
    tags=["Parsers & Utilitários"]
)
def parse_movimentacoes_endpoint(payload: List[Dict[str, Any]]):
    return parse_movements_json(payload)


@app.post(
    "/processo/extrato",
    summary="Extrato Completo do Processo para IA (busca, abre e extrai)",
    description="""
Executa o fluxo completo no navegador — pesquisa o número, abre a tela de detalhe
e devolve **todos os dados relevantes do processo** em duas formas:

- `dados`: JSON estruturado (identificação, partes, tribunal, classe, valor da causa,
  monitoramento, mapa de abas e timeline completa de andamentos).
- `extrato_texto`: Markdown compacto, pronto para ser colado no prompt de um LLM.
    """,
    tags=["Extrato para IA"]
)
def extrato_processo(payload: ExtratoRequest):
    if not payload.numero_processo or not payload.numero_processo.strip():
        raise HTTPException(status_code=400, detail="Informe 'numero_processo'.")

    numero = payload.numero_processo.strip()
    try:
        bot = JuridiqBot.get_instance()
        extrato = bot.abrir_e_extrair_processo(
            numero_processo=numero,
            headless=bool(payload.headless),
            max_andamentos=payload.max_andamentos,
        )

        if extrato.get("sucesso") is False:
            raise HTTPException(status_code=502, detail=extrato.get("erro", "Falha ao extrair o processo."))

        if payload.somente_texto:
            return {"numero_processo": numero, "extrato_texto": extrato.get("extrato_texto")}
        return extrato
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Erro ao gerar extrato do processo '{numero}': {e}")
        raise HTTPException(status_code=500, detail=f"Erro interno no bot: {str(e)}")


@app.get(
    "/processo/extrato",
    summary="Extrato Completo do Processo para IA (GET Query Params)",
    description="Versão GET de `/processo/extrato`. Ex: `/processo/extrato?numero=1016074-12.2026.4.01.3307`",
    tags=["Extrato para IA"]
)
def extrato_processo_get(
    numero: Optional[str] = Query(None, description="Número CNJ do processo"),
    max_andamentos: int = Query(0, description="Limite de andamentos no texto (0 = todos)"),
    somente_texto: bool = Query(False, description="Retornar apenas o Markdown"),
    headless: bool = Query(False, description="Executar o navegador oculto")
):
    return extrato_processo(ExtratoRequest(
        numero_processo=numero,
        max_andamentos=max_andamentos,
        somente_texto=somente_texto,
        headless=headless,
    ))


@app.post(
    "/processo/extrato-atual",
    summary="Extrato do Processo Já Aberto na Tela",
    description="Não navega nada: apenas lê o HTML da aba atualmente aberta no navegador e gera o extrato para IA.",
    tags=["Extrato para IA"]
)
def extrato_processo_atual(max_andamentos: int = Query(0, description="Limite de andamentos no texto (0 = todos)")):
    bot = JuridiqBot.get_instance()
    extrato = bot.extrair_extrato_processo(max_andamentos=max_andamentos)
    if extrato.get("sucesso") is False:
        raise HTTPException(status_code=409, detail=extrato.get("erro", "Nenhuma página ativa no navegador."))
    return extrato


@app.post(
    "/parse/processo",
    summary="Parsear HTML da Tela de Processo (offline)",
    description="Recebe o HTML bruto da página de detalhe do processo e devolve o extrato estruturado + Markdown, sem abrir o navegador.",
    tags=["Extrato para IA"]
)
def parse_processo_html(payload: ExtratoHtmlRequest):
    if not payload.html or not payload.html.strip():
        raise HTTPException(status_code=400, detail="Campo 'html' vazio.")

    dados = parse_lawsuit_detail(payload.html)
    texto = build_lawsuit_ai_extract(dados, max_andamentos=payload.max_andamentos)

    if payload.somente_texto:
        return {"extrato_texto": texto}
    return {"dados": dados, "extrato_texto": texto}


# ==========================================
# ENDPOINTS PARA AGENTES NO-CODE (GPT MAKER)
# ------------------------------------------
# Num agente no-code, a resposta da API vai inteira para o modelo e o prompt é
# a única barreira. Por isso estes dois endpoints não expõem o que o cliente
# não pode ver: /agente/identificar nunca devolve as linhas de outros
# processos, e /agente/andamentos já vem sem os andamentos internos.
# ==========================================

class IdentificarRequest(BaseModel):
    numero_processo: Optional[str] = Field(None, json_schema_extra={"example": "1016074-12.2026.4.01.3307"}, description="Número CNJ, completo ou parcial")
    nome: Optional[str] = Field(None, json_schema_extra={"example": "Marcos Vinicius"}, description="Nome da parte informado pela pessoa")
    ano: Optional[str] = Field(None, json_schema_extra={"example": "2026"}, description="Ano em que a ação começou")
    tribunal: Optional[str] = Field(None, json_schema_extra={"example": "TRF1"}, description="Sigla do tribunal (TJBA, TRF1, TRT5) ou 'federal'/'estadual'/'trabalhista'")
    headless: bool = Field(default=True, description="Executar o navegador oculto")


class AndamentosRequest(BaseModel):
    numero_processo: str = Field(..., json_schema_extra={"example": "1016074-12.2026.4.01.3307"}, description="Número CNJ completo do processo já identificado")
    headless: bool = Field(default=True, description="Executar o navegador oculto")


# Qual pergunta fazer em seguida, conforme o que diferencia os candidatos
PERGUNTAS_DESAMBIGUACAO = {
    "ano": "Em que ano essa ação começou?",
    "tribunal": "Esse processo é de que área — trabalhista, previdenciário, cível? Se souber o tribunal ou o estado, também ajuda.",
    "grau": "Você sabe se esse processo está em primeira ou em segunda instância?",
    "numero": "Você tem o número do processo em mãos? Pode ser só o começo dele.",
}


# A pessoa raramente diz "TRF1"; ela diz a área. Só traduzimos o que é seguro
# traduzir: 'previdenciário' corre tanto na Justiça Federal quanto na Estadual
# (competência delegada), e 'cível' existe nas duas — mapear qualquer um dos
# dois descartaria o processo certo.
APELIDOS_JUSTICA = {
    "federal": "justiça federal",
    "estadual": "justiça estadual",
    "trabalhista": "justiça do trabalho",
    "trabalho": "justiça do trabalho",
    "eleitoral": "justiça eleitoral",
}


def _combina_tribunal(decodificado: Dict[str, Any], termo: str) -> bool:
    """
    Compara o termo dito pela pessoa ('TRF1', 'federal', 'BA') com o CNJ decodificado.

    Termo que não sabemos interpretar não filtra nada — descartar candidatos com
    base num palpite é pior do que fazer mais uma pergunta.
    """
    termo = (termo or "").strip().lower()
    if not termo:
        return True

    alvos = " ".join(str(v) for v in decodificado.values() if v).lower()
    if termo in alvos:
        return True

    traduzido = APELIDOS_JUSTICA.get(termo)
    if traduzido is None:
        return True

    return traduzido in alvos


@app.post(
    "/agente/identificar",
    summary="Identificar o Processo da Pessoa (sem expor terceiros)",
    description="""
Recebe o que a pessoa informou e responde **uma** de quatro coisas:

- `identificado` — sobrou um único processo; devolve o número para chamar `/agente/andamentos`.
- `ambiguo` — há mais de um candidato. Devolve **apenas a próxima pergunta a fazer**,
  nunca a lista de processos encontrados.
- `nao_encontrado` — nenhum processo bate com o que foi informado.
- `sem_filtro` — nada foi informado.

O resultado bruto da busca (que mistura processos de vários clientes) não sai daqui
em nenhuma hipótese.
    """,
    tags=["Agente (GPT Maker)"]
)
def agente_identificar(payload: IdentificarRequest):
    termo = (payload.numero_processo or payload.nome or "").strip()
    if not termo:
        return {
            "status": "sem_filtro",
            "mensagem": "Peça o número do processo ou o nome completo da parte.",
        }

    try:
        bot = JuridiqBot.get_instance()
        linhas = bot.buscar_processo(numero_busca=termo, headless=payload.headless)
    except Exception as e:
        logger.error(f"Erro ao identificar processo: {e}")
        raise HTTPException(status_code=502, detail=f"Não foi possível consultar o Juridiq: {e}")

    candidatos = []
    for linha in linhas:
        numero = linha.get("numero_processo")
        if not numero:
            continue
        cnj = decodificar_cnj(numero)
        if payload.ano and cnj.get("ano") != payload.ano.strip():
            continue
        if payload.tribunal and not _combina_tribunal(cnj, payload.tribunal):
            continue
        candidatos.append({**linha, "cnj": cnj})

    if not candidatos:
        return {
            "status": "nao_encontrado",
            "mensagem": "Não encontrei processo com esses dados. Confirme o número ou o nome completo da parte.",
        }

    if len(candidatos) == 1:
        unico = candidatos[0]
        cnj = unico["cnj"]
        return {
            "status": "identificado",
            "numero_processo": unico["numero_processo"],
            "grau": unico.get("grau"),
            "tribunal": cnj.get("tribunal"),
            "ano": cnj.get("ano"),
            "partes": unico.get("partes"),
            "mensagem": (
                f"Processo {unico['numero_processo']}"
                + (f", {cnj['tribunal']}" if cnj.get("tribunal") else "")
                + (f", {unico['grau']}" if unico.get("grau") else "")
                + ". Confirme com a pessoa e então consulte os andamentos."
            ),
        }

    # Mais de um candidato: escolhe a pergunta que melhor separa, sem revelar nada.
    def variam(extrator) -> bool:
        return len({extrator(c) for c in candidatos}) > 1

    discrimina = {
        "ano": variam(lambda c: c["cnj"].get("ano")),
        "tribunal": variam(lambda c: c["cnj"].get("tribunal")),
        "grau": variam(lambda c: c.get("grau")),
        "numero": True,
    }
    # Não repita uma pergunta que a pessoa já respondeu — se a resposta dela não
    # estreitou, passe para o próximo critério em vez de insistir no mesmo.
    ja_respondido = {"ano": bool(payload.ano), "tribunal": bool(payload.tribunal)}

    proxima = next(
        (campo for campo in ("ano", "tribunal", "grau", "numero")
         if discrimina[campo] and not ja_respondido.get(campo)),
        "numero",
    )

    return {
        "status": "ambiguo",
        "pergunte": proxima,
        "mensagem": PERGUNTAS_DESAMBIGUACAO[proxima],
    }


@app.post(
    "/agente/andamentos",
    summary="Andamentos do Processo Já Identificado (sem andamentos internos)",
    description="""
Abre o processo e devolve a linha do tempo pronta para o agente ler ao cliente.

Andamentos marcados como **'Somente interno'** são removidos antes de sair — são
anotações do escritório, não conteúdo de cliente.

Chame apenas com um número vindo de `/agente/identificar` com status `identificado`,
ou informado integralmente pela própria pessoa.
    """,
    tags=["Agente (GPT Maker)"]
)
def agente_andamentos(payload: AndamentosRequest):
    numero = payload.numero_processo.strip()
    if not numero:
        raise HTTPException(status_code=400, detail="Informe 'numero_processo'.")

    try:
        bot = JuridiqBot.get_instance()
        resultado = bot.abrir_e_extrair_processo(numero_processo=numero, headless=payload.headless)
    except Exception as e:
        logger.error(f"Erro ao consultar andamentos de '{numero}': {e}")
        raise HTTPException(status_code=502, detail=f"Não foi possível consultar o Juridiq: {e}")

    if not resultado.get("sucesso"):
        return {
            "status": "falhou",
            "mensagem": "Não consegui abrir esse processo agora. Peça desculpas e encaminhe ao escritório.",
            "detalhe": resultado.get("erro"),
        }

    dados = remover_andamentos_internos(resultado.get("dados", {}))
    proc = dados.get("processo", {})
    movs = dados.get("andamentos", {})
    itens = movs.get("itens", [])

    return {
        "status": "ok",
        "numero_processo": proc.get("numero_cnj"),
        "situacao": proc.get("status"),
        "tribunal": proc.get("tribunal"),
        "instancia": proc.get("grau_principal"),
        "assunto": proc.get("assunto"),
        "partes": f"{proc.get('polo_ativo') or '-'} x {proc.get('polo_passivo') or '-'}",
        "total_andamentos": movs.get("total", 0),
        "ultimo_andamento": (
            {
                "data": itens[0].get("data"),
                "hora": itens[0].get("hora"),
                "ha": itens[0].get("ha"),
                "conteudo": itens[0].get("conteudo"),
            } if itens else None
        ),
        "andamentos": [
            {
                "data": m.get("data"),
                "hora": m.get("hora"),
                "instancia": m.get("instancia"),
                "conteudo": m.get("conteudo"),
            }
            for m in itens
        ],
        "nao_consultado": dados.get("avisos", []),
        "extrato_texto": build_lawsuit_ai_extract(dados),
    }


def start_server(host: str = "0.0.0.0", port: int = 8000):
    """Inicia o servidor Uvicorn da API REST."""
    logger.info(f"Iniciando servidor de API REST em http://{host}:{port}...")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start_server()
