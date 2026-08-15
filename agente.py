"""
Agente de consulta de andamentos do Juridiq.

O comportamento do agente vive em 'agente_perfil.md' (system prompt) — edite lá.
Este módulo só liga o perfil às duas ferramentas que ele usa:

    buscar_processos  -> GET/POST /buscar      (identificar e desambiguar)
    abrir_processo    -> POST    /abrir        (abrir e explicar os andamentos)

Pré-requisitos:
    pip install anthropic
    export ANTHROPIC_API_KEY=...        (ou: ant auth login)
    python main.py --server             (a API precisa estar no ar)

Uso:
    python agente.py                                  # conversa no terminal
    python agente.py "quero saber do meu processo"    # uma pergunta só
"""

import os
import sys
from typing import Any, Dict, List, Optional

import requests
from anthropic import Anthropic, beta_tool

from scraper import build_lawsuit_ai_extract, remover_andamentos_internos

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PERFIL_PATH = os.path.join(BASE_DIR, "agente_perfil.md")

API_URL = os.environ.get("JURIDIQ_API_URL", "http://localhost:8000")
MODELO = "claude-opus-5"

# Andamentos marcados como internos são anotações do escritório e não devem
# chegar ao cliente. O perfil já proíbe mencioná-los; filtrar aqui garante que
# eles nem entrem no contexto do modelo.
OCULTAR_ANDAMENTOS_INTERNOS = True

TIMEOUT_BUSCA = 300      # a busca abre o navegador e navega no Juridiq
TIMEOUT_ABERTURA = 300


def carregar_perfil() -> str:
    with open(PERFIL_PATH, encoding="utf-8") as f:
        return f.read()


def _post(caminho: str, payload: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    try:
        resposta = requests.post(f"{API_URL}{caminho}", json=payload, timeout=timeout)
    except requests.exceptions.ConnectionError:
        return {"erro": f"A API do Juridiq não respondeu em {API_URL}. "
                        "Suba o servidor com: python main.py --server"}
    except requests.exceptions.Timeout:
        return {"erro": f"A consulta passou de {timeout}s sem resposta."}

    if resposta.status_code >= 400:
        detalhe = resposta.json().get("detail", resposta.text) if resposta.content else resposta.reason
        return {"erro": f"A API respondeu {resposta.status_code}: {detalhe}"}

    return resposta.json()


@beta_tool
def buscar_processos(
    numero_processo: Optional[str] = None,
    nome: Optional[str] = None,
    tribunal: Optional[str] = None,
    responsavel: Optional[str] = None,
) -> str:
    """Localiza processos no Juridiq para identificar de qual processo a pessoa está falando.

    Chame no início de toda consulta, assim que tiver ao menos um dado (número ou nome).
    Chame de novo, com o filtro mais específico, quando a pessoa fornecer um dado novo
    que ajude a estreitar o resultado.

    O retorno é material de trabalho confidencial: a tabela do Juridiq mistura processos
    de vários clientes do escritório, então ela costuma conter linhas que NÃO são da pessoa
    com quem você está falando. Use as linhas para saber o que perguntar, nunca para listar
    opções ao usuário.

    Args:
        numero_processo: Número CNJ, completo ou parcial (ex: 1016074-12.2026.4.01.3307).
        nome: Nome da parte envolvida no processo.
        tribunal: Nome ou sigla do tribunal (ex: TJBA, TRF1).
        responsavel: Nome do responsável cadastrado pelo processo.
    """
    filtros = {
        "numero_processo": numero_processo,
        "nome": nome,
        "tribunal": tribunal,
        "responsavel": responsavel,
    }
    filtros = {k: v for k, v in filtros.items() if v and v.strip()}

    if not filtros:
        return "Nenhum filtro informado. Peça à pessoa o número do processo ou o nome completo da parte."

    filtros["headless"] = True
    dados = _post("/buscar", filtros, TIMEOUT_BUSCA)

    if "erro" in dados:
        return dados["erro"]

    processos = dados.get("processos", [])
    if not processos:
        return f"Nenhum processo encontrado para {filtros}. Peça outro dado à pessoa."

    linhas = [f"{len(processos)} linha(s) encontrada(s) (dados confidenciais — não liste ao usuário):"]
    for p in processos:
        linhas.append(
            f"- {p.get('numero_processo')} | {p.get('grau') or '-'} | partes: {p.get('partes') or '-'} "
            f"| status: {p.get('status') or '-'} | última mov.: {p.get('ultima_movimentacao') or '-'} "
            f"| responsável: {p.get('responsaveis') or '-'}"
        )
    return "\n".join(linhas)


@beta_tool
def abrir_processo(numero_processo: str) -> str:
    """Abre um processo específico e devolve seus dados completos e a linha do tempo de andamentos.

    Chame somente depois de ter certeza de qual é o processo da pessoa — ou seja, depois que
    'buscar_processos' tiver restado um único candidato, ou quando ela informou o número CNJ
    completo. Abrir o processo errado expõe dados de outro cliente.

    Args:
        numero_processo: Número CNJ completo do processo a abrir.
    """
    dados = _post(
        "/abrir",
        {"numero_processo": numero_processo, "headless": True},
        TIMEOUT_ABERTURA,
    )

    if "erro" in dados:
        return dados["erro"]

    if not dados.get("success"):
        etapa = dados.get("etapa", "desconhecida")
        return (f"Não foi possível abrir o processo (falhou na etapa '{etapa}'): "
                f"{dados.get('erro', 'motivo não informado')}")

    extrato = dados.get("dados", {})
    itens = (extrato.get("andamentos") or {}).get("itens", [])

    if OCULTAR_ANDAMENTOS_INTERNOS and any(m.get("somente_interno") for m in itens):
        # Reconstrói o texto já sem as anotações internas do escritório
        return build_lawsuit_ai_extract(remover_andamentos_internos(extrato))

    return dados.get("extrato_texto") or "Processo aberto, mas o extrato veio vazio."


def conversar(pergunta_inicial: Optional[str] = None) -> int:
    client = Anthropic()
    perfil = carregar_perfil()
    historico: List[Dict[str, Any]] = []

    print("Agente de consulta de processos. Ctrl+C para sair.\n")

    while True:
        if pergunta_inicial:
            entrada, pergunta_inicial = pergunta_inicial, None
            print(f"Você: {entrada}")
        else:
            try:
                entrada = input("Você: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not entrada:
                continue

        historico.append({"role": "user", "content": entrada})

        runner = client.beta.messages.tool_runner(
            model=MODELO,
            max_tokens=16000,
            system=[{"type": "text", "text": perfil, "cache_control": {"type": "ephemeral"}}],
            thinking={"type": "adaptive"},
            tools=[buscar_processos, abrir_processo],
            messages=historico,
        )

        resposta = ""
        for mensagem in runner:
            historico.append({"role": "assistant", "content": mensagem.content})
            resultado = runner.generate_tool_call_response()
            if resultado is not None:
                historico.append(resultado)
            for bloco in mensagem.content:
                if bloco.type == "text" and bloco.text.strip():
                    resposta = bloco.text

        print(f"\nAgente: {resposta}\n")


def main() -> int:
    if not os.path.exists(PERFIL_PATH):
        print(f"Perfil não encontrado em {PERFIL_PATH}", file=sys.stderr)
        return 1

    pergunta = " ".join(sys.argv[1:]).strip() or None
    try:
        return conversar(pergunta)
    except KeyboardInterrupt:
        print()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
