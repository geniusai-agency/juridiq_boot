"""
Testes automatizados da Juridiq Bot REST API.

Diferente de um script que só imprime respostas, aqui cada teste VALIDA o
contrato do endpoint e o script termina com código de saída != 0 se algo
quebrar — dá para usar em CI ou num hook de pré-commit.

Os testes são separados em três grupos:

  offline  Não precisa de servidor nem de navegador. Roda o parser direto
           sobre 'pages/processo_open.html'.
  rapido   Precisa do servidor no ar, mas não abre o navegador.
  full     Abre o Chromium de verdade e navega no Juridiq (lento, exige sessão
           válida). Só roda com '--full'.

Uso:
    python test_api.py                      # offline + rapido
    python test_api.py --offline            # só o parser, sem servidor nem navegador
    python test_api.py --full               # tudo, incluindo navegador
    python test_api.py "1016074-12.2026.4.01.3307"   # termo posicional: já implica --full
    python test_api.py "Sirleis Santos Santana"      # texto sem dígitos vira busca por nome
    python test_api.py --full --numero 1016074-12.2026.4.01.3307 --nome "Fulano"
    python test_api.py --url http://localhost:8000 --verbose
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_EXEMPLO = os.path.join(BASE_DIR, "pages", "processo_open.html")

# Preenchidos pelos argumentos de linha de comando em main()
BASE_URL = "http://localhost:8000"
NUMERO_PROCESSO = "1016074-12.2026.4.01.3307"
NOME_PARTE = "Sirleis Santos Santana"
VERBOSE = False

TIMEOUT_RAPIDO = 30       # endpoints que não tocam o navegador
TIMEOUT_NAVEGADOR = 300   # login + busca + abertura de processo


class Pular(Exception):
    """Sinaliza que o teste não se aplica no ambiente atual."""


# ==========================================================
# HTTP (stdlib, sem dependências externas)
# ==========================================================

def _requisitar(metodo: str, caminho: str, payload: Optional[dict], timeout: int) -> Tuple[int, Any]:
    """Executa a chamada e devolve (status_http, corpo_json). Erros HTTP viram retorno, não exceção."""
    url = f"{BASE_URL}{caminho}"
    corpo = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"User-Agent": "JuridiqTest/2.0", "Accept": "application/json"}
    if corpo:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=corpo, headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            bruto = resp.read().decode("utf-8")
            return resp.getcode(), (json.loads(bruto) if bruto else None)
    except urllib.error.HTTPError as e:
        bruto = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(bruto)
        except json.JSONDecodeError:
            return e.code, {"detail": bruto}
    except urllib.error.URLError as e:
        raise Pular(f"Servidor indisponível em {BASE_URL} ({e.reason}). Suba com: python main.py --server")
    except TimeoutError:
        raise AssertionError(f"{metodo} {caminho} estourou o timeout de {timeout}s")


def get(caminho: str, timeout: int = TIMEOUT_RAPIDO, **params) -> Tuple[int, Any]:
    if params:
        limpos = {k: v for k, v in params.items() if v is not None}
        caminho += "?" + urllib.parse.urlencode(limpos)
    return _requisitar("GET", caminho, None, timeout)


def post(caminho: str, payload: dict, timeout: int = TIMEOUT_RAPIDO) -> Tuple[int, Any]:
    return _requisitar("POST", caminho, payload, timeout)


# ==========================================================
# Asserções e utilidades de saída
# ==========================================================

def exigir(condicao: Any, mensagem: str):
    if not condicao:
        raise AssertionError(mensagem)


def exigir_status(esperado: int, recebido: int, corpo: Any):
    if recebido != esperado:
        raise AssertionError(f"esperado HTTP {esperado}, recebido {recebido}: {_resumir(corpo)}")


def exigir_chaves(dado: Any, chaves: List[str], contexto: str):
    exigir(isinstance(dado, dict), f"{contexto}: esperado objeto JSON, veio {type(dado).__name__}")
    faltando = [c for c in chaves if c not in dado]
    exigir(not faltando, f"{contexto}: chaves ausentes na resposta: {faltando}")


def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def _resumir(dado: Any, limite: int = 400) -> str:
    texto = json.dumps(dado, ensure_ascii=False) if not isinstance(dado, str) else dado
    return texto if len(texto) <= limite else texto[:limite] + f"... (+{len(texto) - limite} caracteres)"


def detalhar(rotulo: str, dado: Any):
    """Imprime o corpo completo apenas em modo --verbose; senão, um resumo."""
    if VERBOSE:
        print(f"      {rotulo}:")
        print("      " + json.dumps(dado, ensure_ascii=False, indent=2).replace("\n", "\n      "))
    else:
        print(f"      {rotulo}: {_resumir(dado)}")


# ==========================================================
# Registro dos testes
# ==========================================================

TESTES: List[Tuple[str, str, Callable[[], None]]] = []


def teste(nome: str, grupo: str):
    def decorador(fn):
        TESTES.append((nome, grupo, fn))
        return fn
    return decorador


# ---------- Grupo OFFLINE: parser puro, sem servidor ----------

@teste("Parser extrai o processo do HTML de exemplo", "offline")
def t_parser_offline():
    try:
        from scraper import parse_lawsuit_detail, build_lawsuit_ai_extract
    except ImportError as e:
        raise Pular(f"Dependências do parser indisponíveis ({e}). Instale com: pip install -r requirements.txt")

    if not os.path.exists(HTML_EXEMPLO):
        raise Pular(f"HTML de exemplo não encontrado em {HTML_EXEMPLO}")

    with open(HTML_EXEMPLO, encoding="utf-8") as f:
        html = f.read()

    dados = parse_lawsuit_detail(html)
    exigir(dados.get("sucesso"), f"parser falhou: {dados.get('erro')}")

    proc = dados["processo"]
    exigir(proc.get("numero_cnj"), "número CNJ não extraído")
    exigir(proc.get("tribunal"), "tribunal não extraído")
    exigir(proc.get("polo_ativo") and proc.get("polo_passivo"), "polos ativo/passivo não separados")
    exigir(proc["valor_causa"]["valor"] is not None, "valor da causa não convertido para número")

    total = dados["andamentos"]["total"]
    exigir(total > 0, "nenhum andamento extraído")
    exigir(
        len(dados["andamentos"]["itens"]) == total,
        f"contador ({total}) diverge da lista ({len(dados['andamentos']['itens'])})",
    )

    primeiro = dados["andamentos"]["itens"][0]
    exigir_chaves(primeiro, ["data_iso", "conteudo", "origem", "instancia"], "andamento")
    exigir(primeiro["origem"] in ("Manual", "Tribunal"), f"origem inválida: {primeiro['origem']}")

    texto = build_lawsuit_ai_extract(dados)
    exigir(texto.startswith("# Processo"), "extrato Markdown não começa com o cabeçalho do processo")
    exigir("## Andamentos" in texto, "seção de andamentos ausente no Markdown")

    print(f"      {proc['numero_cnj']} | {total} andamentos | {len(texto)} caracteres de extrato")


@teste("Parser degrada sem quebrar em HTML inválido", "offline")
def t_parser_html_invalido():
    try:
        from scraper import parse_lawsuit_detail
    except ImportError as e:
        raise Pular(f"Dependências do parser indisponíveis ({e})")

    vazio = parse_lawsuit_detail("")
    exigir(vazio.get("sucesso") is False, "HTML vazio deveria retornar sucesso=False")

    lixo = parse_lawsuit_detail("<html><body><p>nada aqui</p></body></html>")
    exigir(lixo.get("sucesso") is True, "HTML sem processo deveria ser processado sem exceção")
    exigir(lixo["processo"]["numero_cnj"] is None, "não deveria inventar um número CNJ")
    exigir(lixo["avisos"], "deveria registrar avisos quando não encontra dados")
    print(f"      {len(lixo['avisos'])} aviso(s) gerado(s) corretamente")


def cnj_em_coluna_errada(linha: dict) -> bool:
    """True se o número CNJ aparecer em campos que não deveriam contê-lo."""
    suspeitos = ["status", "partes", "ultima_movimentacao", "responsaveis", "etiquetas"]
    return any(re.search(r"\d{7}-\d{2}\.\d{4}", linha.get(campo) or "") for campo in suspeitos)


@teste("Tabela de busca mapeia as colunas pelo cabeçalho", "offline")
def t_tabela_busca():
    try:
        from scraper import parse_lawsuits_table
    except ImportError as e:
        raise Pular(f"Dependências do parser indisponíveis ({e})")

    html_busca = os.path.join(BASE_DIR, "pages", "page_pesquisa.html")
    if not os.path.exists(html_busca):
        raise Pular(f"HTML de busca não encontrado em {html_busca}")

    with open(html_busca, encoding="utf-8") as f:
        linhas = parse_lawsuits_table(f.read())

    exigir(linhas, "nenhuma linha extraída da tabela de resultados")
    primeira = linhas[0]

    # O bug clássico aqui era o mapeamento posicional trocar os campos entre si.
    exigir(
        re.fullmatch(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}", primeira["numero_processo"] or ""),
        f"'numero_processo' deveria conter só o CNJ, veio: {primeira['numero_processo']!r}",
    )
    exigir(
        "X" in (primeira["partes"] or ""),
        f"'partes' deveria trazer o confronto das partes, veio: {primeira['partes']!r}",
    )
    exigir(
        not cnj_em_coluna_errada(primeira),
        "o número do processo vazou para outra coluna — mapeamento posicional de volta?",
    )
    exigir(primeira.get("status"), "'status' não extraído")
    exigir(primeira.get("grau"), "'grau' não separado do número do processo")
    exigir(primeira.get("resumo", "").startswith("Processo:"), "resumo não está rotulado")

    print(f"      {primeira['numero_processo']} | {primeira['grau']} | "
          f"{primeira['status']} | resp: {primeira.get('responsaveis')}")


@teste("Tabela de busca ignora HTML sem resultados", "offline")
def t_tabela_busca_vazia():
    try:
        from scraper import parse_lawsuits_table
    except ImportError as e:
        raise Pular(f"Dependências do parser indisponíveis ({e})")

    exigir(parse_lawsuits_table("") == [], "HTML vazio deveria devolver lista vazia")
    exigir(parse_lawsuits_table("<html><body><p>oi</p></body></html>") == [],
           "HTML sem tabela deveria devolver lista vazia")
    sem_linhas = parse_lawsuits_table(
        "<table><thead><tr><th>Partes</th><th>Número do Processo</th></tr></thead>"
        "<tbody><tr><td colspan='2'>Nenhum resultado encontrado</td></tr></tbody></table>"
    )
    exigir(sem_linhas == [], f"linha 'Nenhum resultado' não deveria virar processo: {sem_linhas}")
    print("      HTML vazio, sem tabela e sem resultados tratados corretamente")


# ---------- Grupo RÁPIDO: servidor no ar, sem navegador ----------

@teste("GET / responde com o serviço online", "rapido")
def t_raiz():
    status, dado = get("/")
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["status", "service", "docs_url"], "GET /")
    exigir(dado["status"] == "online", f"status inesperado: {dado['status']}")
    print(f"      {dado['service']} | docs em {BASE_URL}{dado['docs_url']}")


@teste("GET /status informa a saúde do navegador", "rapido")
def t_status():
    status, dado = get("/status")
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["status", "browser_active"], "GET /status")
    exigir(isinstance(dado["browser_active"], bool), "browser_active deveria ser booleano")
    print(f"      navegador ativo: {dado['browser_active']} | url: {dado.get('current_url')}")


@teste("POST /parse/processo extrai o HTML enviado", "rapido")
def t_parse_processo():
    if not os.path.exists(HTML_EXEMPLO):
        raise Pular(f"HTML de exemplo não encontrado em {HTML_EXEMPLO}")

    with open(HTML_EXEMPLO, encoding="utf-8") as f:
        html = f.read()

    status, dado = post("/parse/processo", {"html": html, "max_andamentos": 5}, timeout=60)
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["dados", "extrato_texto"], "POST /parse/processo")
    exigir(dado["dados"]["sucesso"], "extração retornou sucesso=False")
    exigir(dado["dados"]["processo"]["numero_cnj"], "número CNJ ausente no extrato")
    exigir(dado["extrato_texto"].startswith("# Processo"), "extrato Markdown malformado")
    print(f"      {dado['dados']['processo']['numero_cnj']} | "
          f"{dado['dados']['andamentos']['total']} andamentos")


@teste("POST /parse/processo rejeita HTML vazio com 400", "rapido")
def t_parse_processo_vazio():
    status, dado = post("/parse/processo", {"html": "   "})
    exigir_status(400, status, dado)
    exigir("detail" in dado, "resposta de erro deveria trazer 'detail'")
    print(f"      erro esperado: {dado['detail']}")


@teste("POST /buscar sem parâmetros rejeita com 400", "rapido")
def t_buscar_sem_parametros():
    status, dado = post("/buscar", {})
    exigir_status(400, status, dado)
    exigir("detail" in dado, "resposta de erro deveria trazer 'detail'")
    print(f"      erro esperado: {_resumir(dado['detail'], 120)}")


@teste("POST /parse/movimentacoes limpa o JSON bruto", "rapido")
def t_parse_movimentacoes():
    payload = [{
        "id": 1,
        "data": "2026-08-14T13:44:00",
        "conteudo": "<p>MONITORAMENTO&nbsp;REALIZADO<br>ANDAMENTO ENVIADO</p>",
        "origin": "manual",
        "user": "Ana Luísa Araújo",
        "codProcesso": 99,
    }]
    status, dado = post("/parse/movimentacoes", payload)
    exigir_status(200, status, dado)
    exigir(len(dado) == 1, f"esperado 1 item, veio {len(dado)}")
    item = dado[0]
    exigir("<p>" not in item["conteudo"], "tags HTML não foram removidas")
    exigir("&nbsp;" not in item["conteudo"], "entidades HTML não foram decodificadas")
    exigir(
        "REALIZADO ANDAMENTO" in item["conteudo"],
        f"o <br> foi removido sem separar as frases: {item['conteudo']!r}",
    )
    exigir(item["origem"] == "Manual", f"origem esperada 'Manual', veio '{item['origem']}'")
    exigir(item["data"].startswith("14/08/2026"), f"data não formatada: {item['data']}")
    print(f"      {item['data']} | {item['origem']} | {item['conteudo'][:40]}...")


@teste("POST /parse/publicacoes estrutura o payload do DJEN", "rapido")
def t_parse_publicacoes():
    payload = {
        "totalResults": 1,
        "totalPages": 1,
        "summary": {"unreadAlerts": 3, "unreadPublications": 2},
        "data": [{
            "id": 10,
            "title": "Intimação",
            "processNumber": NUMERO_PROCESSO,
            "content": "Orgao: 2ª Vara Federal Data: 14/08/2026 Inteiro teor: https://pje.trf1.jus.br/doc/123",
            "isRead": False,
        }],
    }
    status, dado = post("/parse/publicacoes", payload)
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["total_resultados", "alertas_nao_lidos", "publicacoes"], "POST /parse/publicacoes")
    pub = dado["publicacoes"][0]
    exigir(pub["inteiro_teor_url"] == "https://pje.trf1.jus.br/doc/123", f"URL não extraída: {pub['inteiro_teor_url']}")
    exigir(dado["alertas_nao_lidos"] == 3, "contador de alertas não lidos incorreto")
    print(f"      {dado['total_resultados']} publicação(ões) | {dado['alertas_nao_lidos']} alertas não lidos")


# ---------- Grupo FULL: abre o navegador de verdade ----------

@teste("POST /buscar localiza processos por nome", "full")
def t_buscar_por_nome():
    status, dado = post("/buscar", {"nome": NOME_PARTE, "headless": True}, timeout=TIMEOUT_NAVEGADOR)
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["success", "query", "tipo_busca", "total_encontrados", "processos"], "POST /buscar")
    exigir(dado["success"], "busca retornou success=False")
    exigir(dado["query"] == NOME_PARTE, f"query ecoada errada: {dado['query']}")
    exigir(isinstance(dado["processos"], list), "'processos' deveria ser lista")
    exigir(
        dado["total_encontrados"] == len(dado["processos"]),
        f"contador ({dado['total_encontrados']}) diverge da lista ({len(dado['processos'])})",
    )
    print(f"      tipo={dado['tipo_busca']} | {dado['total_encontrados']} resultado(s)")

    if dado["processos"]:
        primeira = dado["processos"][0]
        exigir(
            primeira.get("numero_processo"),
            f"a API está descartando 'numero_processo' nos resultados: {_resumir(primeira)}",
        )
        exigir(
            not cnj_em_coluna_errada(primeira),
            f"colunas trocadas na tabela de resultados: {_resumir(primeira)}",
        )
        detalhar("primeiro resultado", primeira)


@teste("POST /abrir abre o processo e devolve o extrato completo", "full")
def t_abrir_com_extrato():
    status, dado = post(
        "/abrir",
        {"numero_processo": NUMERO_PROCESSO, "max_andamentos": 10, "headless": True},
        timeout=TIMEOUT_NAVEGADOR,
    )
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["success", "etapa", "message", "browser_active", "total_encontrados"], "POST /abrir")

    if not dado["success"]:
        raise AssertionError(f"falhou na etapa '{dado.get('etapa')}': {dado.get('erro')}")

    exigir(dado["etapa"] == "extracao", f"etapa esperada 'extracao', veio '{dado['etapa']}'")
    exigir_chaves(dado, ["dados", "extrato_texto"], "POST /abrir (extrato)")

    proc = dado["dados"]["processo"]
    exigir(
        so_digitos(proc["numero_cnj"]) == so_digitos(NUMERO_PROCESSO),
        f"abriu o processo errado: pedido {NUMERO_PROCESSO}, veio {proc['numero_cnj']}",
    )
    exigir(proc.get("tribunal"), "tribunal ausente no extrato")
    exigir(dado["extrato_texto"].startswith("# Processo"), "extrato Markdown malformado")

    print(f"      {proc['numero_cnj']} | {proc.get('status')} | "
          f"{dado['dados']['andamentos']['total']} andamentos")
    detalhar("avisos", dado["dados"]["avisos"])


@teste("POST /processo/extrato-atual lê a tela já aberta", "full")
def t_extrato_atual():
    status, dado = post("/processo/extrato-atual", {}, timeout=TIMEOUT_NAVEGADOR)
    if status == 409:
        raise Pular(f"nenhuma tela de processo aberta: {dado.get('detail')}")
    exigir_status(200, status, dado)
    exigir_chaves(dado, ["dados", "extrato_texto"], "POST /processo/extrato-atual")
    exigir(dado["dados"]["sucesso"], "extração da tela atual retornou sucesso=False")
    print(f"      {dado['dados']['processo']['numero_cnj']} | "
          f"{dado['dados']['andamentos']['total']} andamentos")


# ==========================================================
# Runner
# ==========================================================

def executar(grupos: List[str]) -> int:
    selecionados = [(n, g, f) for n, g, f in TESTES if g in grupos]

    print("\n" + "=" * 68)
    print("  TESTES DA JURIDIQ BOT API")
    print(f"  servidor: {BASE_URL} | grupos: {', '.join(grupos)} | {len(selecionados)} teste(s)")
    print("=" * 68)

    passou, falhou, pulou = 0, 0, 0
    falhas: List[Tuple[str, str]] = []

    for indice, (nome, grupo, fn) in enumerate(selecionados, 1):
        print(f"\n[{indice}/{len(selecionados)}] ({grupo}) {nome}")
        try:
            fn()
            print("      ✓ PASSOU")
            passou += 1
        except Pular as e:
            print(f"      – PULADO: {e}")
            pulou += 1
        except AssertionError as e:
            print(f"      ✗ FALHOU: {e}")
            falhou += 1
            falhas.append((nome, str(e)))
        except Exception as e:  # erro inesperado no próprio teste
            print(f"      ✗ ERRO {type(e).__name__}: {e}")
            falhou += 1
            falhas.append((nome, f"{type(e).__name__}: {e}"))

    print("\n" + "=" * 68)
    print(f"  RESULTADO: {passou} passaram | {falhou} falharam | {pulou} pulados")
    if falhas:
        print("-" * 68)
        for nome, motivo in falhas:
            print(f"  ✗ {nome}\n      {motivo}")
    print("=" * 68 + "\n")

    return 1 if falhou else 0


def main() -> int:
    global BASE_URL, NUMERO_PROCESSO, NOME_PARTE, VERBOSE

    parser = argparse.ArgumentParser(
        description="Testes automatizados da Juridiq Bot REST API.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "termo_posicional",
        nargs="?",
        default=None,
        help="Número CNJ ou nome de parte; implica --full (roda também os testes de navegador)",
    )
    parser.add_argument("--url", default=BASE_URL, help="URL base da API (padrão: %(default)s)")
    parser.add_argument("--numero", default=NUMERO_PROCESSO, help="Número CNJ usado nos testes")
    parser.add_argument("--nome", default=NOME_PARTE, help="Nome de parte usado na busca")
    parser.add_argument("--offline", action="store_true", help="Só os testes que não precisam do servidor")
    parser.add_argument("--full", action="store_true", help="Inclui os testes que abrem o navegador (lento)")
    parser.add_argument("--verbose", action="store_true", help="Imprime as respostas JSON completas")
    args = parser.parse_args()

    BASE_URL = args.url.rstrip("/")
    NUMERO_PROCESSO = args.numero
    NOME_PARTE = args.nome
    VERBOSE = args.verbose

    # Termo posicional: roteia para número ou nome conforme o formato, e liga o --full
    if args.termo_posicional:
        termo = args.termo_posicional.strip()
        if len(so_digitos(termo)) >= 8:
            NUMERO_PROCESSO = termo
        else:
            NOME_PARTE = termo
        args.full = True

    if args.offline:
        grupos = ["offline"]
    elif args.full:
        grupos = ["offline", "rapido", "full"]
    else:
        grupos = ["offline", "rapido"]

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    return executar(grupos)


if __name__ == "__main__":
    raise SystemExit(main())
