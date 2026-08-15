import logging
import re
from typing import Dict, Any, Optional, List, Union, Tuple
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger("JuridiqScraper")

# Padrão CNJ: 0000000-00.0000.0.00.0000
CNJ_REGEX = re.compile(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}")
DATE_REGEX = re.compile(r"^(\d{2}/\d{2}/\d{4})\s*(.*)$")
TIME_REGEX = re.compile(r"^\d{1,2}:\d{2}$")
GRAU_REGEX = re.compile(r"^\d+[ºo°]?\s*Grau$", re.IGNORECASE)
MONEY_REGEX = re.compile(r"R\$\s*[\d\.]+,\d{2}")


def fetch_protected_page(session: requests.Session, url: str) -> Optional[str]:
    """
    Realiza uma requisição HTTP GET utilizando a sessão autenticada (requests.Session).
    Retorna o conteúdo HTML retornado caso a requisição seja bem-sucedida.
    """
    try:
        logger.info(f"Requisitando página protegida via requests: {url}")
        response = session.get(url, timeout=15)
        response.raise_for_status()

        if "sign-in" in response.url or "login" in response.url:
            logger.warning(f"Sessão expirada ou não autorizada. Redirecionado para {response.url}")
            return None

        return response.text
    except Exception as e:
        logger.error(f"Erro ao acessar {url}: {e}")
        return None


def is_process_number(term: str) -> bool:
    """Verifica se o termo possui padrão numérico de processo (ex: 0000603-15.2026.5.05.0611)."""
    digits = re.sub(r'\D', '', term)
    return len(digits) >= 10 or "-" in term or "." in term


def open_filter_modal(page) -> bool:
    """Abre o modal/dropdown de filtros clicando no botão 'Filtrar'."""
    try:
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
        except Exception:
            pass

        filter_btn_selectors = [
            "button:has-text('Filtrar')",
            "button[id*='radix-']:has-text('Filtrar')",
            "button:has(svg.lucide-list-filter)"
        ]
        
        filter_btn = None
        for sel in filter_btn_selectors:
            if page.is_visible(sel):
                filter_btn = sel
                break

        if not filter_btn:
            filter_btn = "button:has-text('Filtrar')"

        logger.info(f"Clicando no botão de Filtrar ({filter_btn})...")
        page.click(filter_btn, force=True)
        page.wait_for_timeout(1000)

        try:
            page.wait_for_selector("[role='menu'], [data-radix-menu-content], [role='tablist']", timeout=5000)
            logger.info("Modal de filtro aberto com sucesso.")
            return True
        except Exception as e:
            logger.warning(f"Aviso ao aguardar modal de menu: {e}")
            return True
    except Exception as e:
        logger.error(f"Erro ao abrir modal de filtro: {e}")
        return False


def apply_tab_filter(page, tab_name: str, tab_selectors: List[str], input_selectors: List[str], value: str, option_locators: List[str]) -> bool:
    """
    Função genérica auxiliar para preencher uma aba do modal de filtro sem fechar o modal.
    """
    try:
        logger.info(f"Acessando aba de filtro '{tab_name}' para o valor '{value}'...")

        # Clicar na aba
        tab_loc = None
        for sel in tab_selectors:
            loc = page.locator(sel)
            if loc.count() > 0:
                tab_loc = loc.first
                break

        if tab_loc:
            tab_loc.click(force=True)
            page.wait_for_timeout(600)
        else:
            page.get_by_text(tab_name, exact=True).first.click(force=True)
            page.wait_for_timeout(600)

        # Preencher input
        input_loc = None
        for sel in input_selectors:
            loc = page.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                input_loc = loc.first
                break

        if not input_loc:
            logger.warning(f"Campo de input para a aba '{tab_name}' não foi localizado.")
            return False

        input_loc.fill(value)
        page.wait_for_timeout(1200)

        # Selecionar sugestão/checkbox se disponível
        item_selected = False
        for target_sel in option_locators:
            loc = page.locator(target_sel)
            if loc.count() > 0:
                loc.first.click(force=True)
                page.wait_for_timeout(600)
                item_selected = True
                break

        if not item_selected:
            input_loc.press("Enter")
            page.wait_for_timeout(600)

        return True
    except Exception as e:
        logger.error(f"Erro ao aplicar filtro na aba '{tab_name}': {e}")
        return False


def apply_combined_filters(page, filters: Dict[str, str], timeout: int = 15000) -> bool:
    """
    Aplica MÚLTIPLOS FILTROS SIMULTANEAMENTE no mesmo modal (ex: Responsável + Tribunal + Parte).
    """
    try:
        logger.info(f"Iniciando aplicação de FILTROS COMBINADOS: {filters}")

        if not open_filter_modal(page):
            return False

        # 1. Aplicar Responsável se fornecido
        if filters.get("responsavel"):
            val = filters["responsavel"]
            first_name = val.split()[0] if val.strip() else val
            apply_tab_filter(
                page, "Responsável",
                ["button[id*='trigger-responsavel']", "button[role='tab']:has-text('Responsável')"],
                ["input[placeholder*='Pesquisar responsável' i]", "div[id*='content-responsavel'] input"],
                val,
                [f"div[id*='content-responsavel'] span:has-text('{first_name}')", "div[id*='content-responsavel'] button[role='checkbox']"]
            )

        # 2. Aplicar Parte/Nome se fornecido
        if filters.get("nome") or filters.get("parte"):
            val = filters.get("nome") or filters.get("parte")
            first_name = val.split()[0] if val.strip() else val
            apply_tab_filter(
                page, "Parte",
                ["button[id*='trigger-partes']", "button[role='tab']:has-text('Parte')"],
                ["input[placeholder*='Buscar pessoa por nome' i]", "div[id*='content-partes'] input"],
                val,
                [f"div[id*='content-partes'] label:has-text('{first_name}')", "div[id*='content-partes'] input[type='checkbox']"]
            )

        # 3. Aplicar Tribunal se fornecido
        if filters.get("tribunal"):
            val = filters["tribunal"]
            apply_tab_filter(
                page, "Tribunal",
                ["button[id*='trigger-tribunal']", "button[role='tab']:has-text('Tribunal')"],
                ["input[placeholder*='Digite o tribunal' i]", "div[id*='content-tribunal'] input"],
                val,
                [f"div[id*='content-tribunal'] span:has-text('{val}')", "div[id*='content-tribunal'] input[type='checkbox']"]
            )

        # 4. Aplicar Código se fornecido
        if filters.get("codigo"):
            val = filters["codigo"]
            apply_tab_filter(
                page, "Código",
                ["button[id*='trigger-codigo']", "button[role='tab']:has-text('Código')"],
                ["#code-filter", "input[placeholder*='Digite o código' i]"],
                val,
                []
            )

        # 5. Aplicar Parceiro se fornecido
        if filters.get("parceiro"):
            val = filters["parceiro"]
            apply_tab_filter(
                page, "Parceiro",
                ["button[id*='trigger-parceiro']", "button[role='tab']:has-text('Parceiro')"],
                ["input[placeholder*='Digite o parceiro' i]", "div[id*='content-parceiro'] input"],
                val,
                [f"div[id*='content-parceiro'] span:has-text('{val}')", "div[id*='content-parceiro'] input[type='checkbox']"]
            )

        # Fechar o modal para aplicar todos os filtros combinados juntos
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        except Exception:
            pass

        logger.info("Aguardando atualização da tabela com TODOS OS FILTROS COMBINADOS aplicados...")
        page.wait_for_timeout(3500)
        return True
    except Exception as e:
        logger.error(f"Erro ao aplicar filtros combinados no Playwright: {e}")
        return False


def search_lawsuit_playwright(page, numero_busca: Union[str, List[str]], tipo_busca: Optional[str] = None, filters: Optional[Dict[str, str]] = None, timeout: int = 15000) -> bool:
    """
    Interage com o Playwright para buscar itens únicos, múltiplos itens em lote (Lista) ou Filtros Combinados.
    """
    try:
        # Se um dicionário de múltiplos filtros simultâneos for fornecido:
        if filters and len(filters) > 0:
            return apply_combined_filters(page, filters, timeout=timeout)

        # Se tipo_busca específico for passado:
        if tipo_busca == "parceiro":
            return apply_combined_filters(page, {"parceiro": str(numero_busca)}, timeout=timeout)
        elif tipo_busca == "tribunal":
            return apply_combined_filters(page, {"tribunal": str(numero_busca)}, timeout=timeout)
        elif tipo_busca == "codigo":
            return apply_combined_filters(page, {"codigo": str(numero_busca)}, timeout=timeout)
        elif tipo_busca == "responsavel":
            return apply_combined_filters(page, {"responsavel": str(numero_busca)}, timeout=timeout)
        elif tipo_busca == "parte":
            return apply_combined_filters(page, {"nome": str(numero_busca)}, timeout=timeout)

        # Autodetectar tipo se não passado:
        term_str = str(numero_busca)
        if not is_process_number(term_str):
            logger.info(f"Termo '{term_str}' identificado como NOME. Aplicando filtro de Parte...")
            return apply_combined_filters(page, {"nome": term_str}, timeout=timeout)

        logger.info(f"Termo '{term_str}' identificado como NÚMERO DE PROCESSO. Executando busca direta...")
        search_selectors = [
            "input[placeholder*='Número do processo' i]",
            "input[placeholder*='processo' i]",
            "input[type='search']",
            "input[type='text']"
        ]

        search_input = None
        for sel in search_selectors:
            if page.is_visible(sel):
                search_input = sel
                break

        if not search_input:
            search_trigger = page.locator("button:has-text('Faça uma pesquisa'), span:has-text('Faça uma pesquisa')")
            if search_trigger.count() > 0 and search_trigger.first.is_visible():
                logger.info("Clicando no elemento 'Faça uma pesquisa' no topo da página para abrir o campo de busca...")
                search_trigger.first.click(force=True)
                page.wait_for_timeout(600)
                for sel in search_selectors:
                    if page.is_visible(sel):
                        search_input = sel
                        break

        if not search_input:
            logger.error("Campo de busca por número do processo não foi encontrado na página.")
            return apply_combined_filters(page, {"nome": term_str}, timeout=timeout)

        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
        except Exception:
            pass

        logger.info(f"Preenchendo o número do processo para busca: {term_str}")
        page.fill(search_input, term_str)
        page.press(search_input, "Enter")

        logger.info("Aguardando atualização da tabela de resultados...")
        page.wait_for_timeout(3000)
        return True
    except Exception as e:
        logger.error(f"Erro durante a busca no Playwright: {e}")
        return False


# Cabeçalho exibido na tabela de resultados -> chave do dicionário de saída
COLUNAS_TABELA: Dict[str, str] = {
    "partes": "partes",
    "parte": "partes",
    "número do processo": "numero_processo",
    "numero do processo": "numero_processo",
    "processo": "numero_processo",
    "última movimentação": "ultima_movimentacao",
    "ultima movimentacao": "ultima_movimentacao",
    "movimentação": "ultima_movimentacao",
    "responsáveis": "responsaveis",
    "responsavel": "responsaveis",
    "responsável": "responsaveis",
    "status": "status",
    "situação": "status",
    "etiquetas": "etiquetas",
    "etiqueta": "etiquetas",
    "código": "codigo",
    "codigo": "codigo",
    "tribunal": "tribunal",
    "valor": "valor_causa",
    "valor da causa": "valor_causa",
    "cliente": "cliente",
    "parceiro": "parceiro",
}

STATUS_REGEX = re.compile(
    r"^(ativo|inativo|arquivado|suspenso|baixado|encerrado|finalizado|pendente)$",
    re.IGNORECASE,
)
DATA_BR_REGEX = re.compile(r"^\d{2}/\d{2}/\d{4}$")

# Ordem dos campos no resumo textual de cada linha
ORDEM_RESUMO = [
    ("numero_processo", "Processo"),
    ("grau", "Grau"),
    ("partes", "Partes"),
    ("ultima_movimentacao", "Última movimentação"),
    ("status", "Status"),
    ("responsaveis", "Responsáveis"),
    ("etiquetas", "Etiquetas"),
    ("tribunal", "Tribunal"),
    ("codigo", "Código"),
    ("valor_causa", "Valor da causa"),
]


def _mapear_cabecalho(table) -> Dict[int, str]:
    """
    Lê o <thead> da tabela de resultados e devolve {índice da coluna: campo}.
    Ler o cabeçalho evita a fragilidade de índices fixos — a grade do Juridiq
    muda de colunas conforme os filtros e as preferências do usuário.
    """
    mapa: Dict[int, str] = {}
    cabecalhos = table.select("thead th, thead td")
    if not cabecalhos:
        primeira = table.find("tr")
        cabecalhos = primeira.find_all("th") if primeira else []

    for indice, celula in enumerate(cabecalhos):
        rotulo = _clean(celula.get_text(" ")).lower()
        if rotulo in COLUNAS_TABELA:
            mapa[indice] = COLUNAS_TABELA[rotulo]
    return mapa


def _valor_celula(celula) -> str:
    """
    Texto da célula, preferindo o aria-label quando ele carrega o dado completo
    que a interface abrevia (ex: 'LA' na tela, 'LELIS ADVOCACIA' no aria-label).
    """
    texto = _clean(celula.get_text(" "))

    for filho in celula.find_all(attrs={"aria-label": True}):
        rotulo = _clean(filho.get("aria-label"))
        if not rotulo or rotulo.lower().startswith(("abrir", "selecionar", "select", "ver ", "clique")):
            continue
        if "status do processo:" in rotulo.lower():
            return _clean(rotulo.split(":", 1)[1])
        if texto and len(texto) <= 4 and len(rotulo) > len(texto):
            return rotulo  # iniciais de avatar -> nome completo

    return texto


def _classificar_por_conteudo(valores: List[str]) -> Dict[str, str]:
    """
    Plano B quando a tabela não traz <thead>: identifica cada coluna pelo que
    ela contém (número CNJ, data, status conhecido, separador de partes).
    """
    registro: Dict[str, str] = {}
    for valor in valores:
        if not valor:
            continue
        if "numero_processo" not in registro and CNJ_REGEX.search(valor):
            registro["numero_processo"] = valor
        elif "ultima_movimentacao" not in registro and DATA_BR_REGEX.match(valor):
            registro["ultima_movimentacao"] = valor
        elif "status" not in registro and STATUS_REGEX.match(valor):
            registro["status"] = valor
        elif "partes" not in registro and re.search(r"\s(?:×|X|x)\s", valor) and len(valor) > 10:
            registro["partes"] = valor
    return registro


def parse_lawsuits_table(html_content: str) -> List[Dict[str, str]]:
    """
    Extrai as linhas da tabela de resultados de busca do Juridiq.

    As colunas são resolvidas pelo CABEÇALHO da tabela ('Partes', 'Número do
    Processo', 'Status'...), não por posição fixa — a grade do Juridiq tem
    colunas de seleção e de ações vazias no meio, que faziam o mapeamento
    posicional trocar os campos entre si.
    """
    if not html_content:
        logger.warning("HTML fornecido está vazio.")
        return []

    soup = BeautifulSoup(html_content, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    processos: List[Dict[str, str]] = []

    tabelas = soup.find_all("table")
    if not tabelas:
        logger.warning("Nenhuma tabela de resultados encontrada no HTML.")
        return []

    for tabela in tabelas:
        mapa = _mapear_cabecalho(tabela)
        linhas = tabela.select("tbody tr") or [
            tr for tr in tabela.find_all("tr") if not tr.find("th")
        ]

        for linha in linhas:
            celulas = linha.select("td, [role='gridcell']")
            if not celulas:
                continue

            valores = [_valor_celula(c) for c in celulas]
            if not any(valores):
                continue

            if mapa:
                registro = {
                    campo: valores[indice]
                    for indice, campo in mapa.items()
                    if indice < len(valores) and valores[indice]
                }
            else:
                registro = _classificar_por_conteudo(valores)

            # A célula do processo traz grau e número juntos: '1º Grau - 1016074-12...'
            bruto_numero = registro.get("numero_processo", "")
            if bruto_numero:
                cnj = CNJ_REGEX.search(bruto_numero)
                grau = re.search(r"\d+[ºo°]?\s*Grau", bruto_numero, re.IGNORECASE)
                if cnj:
                    registro["numero_processo"] = cnj.group(0)
                if grau:
                    registro["grau"] = _clean(grau.group(0))

            if not registro.get("numero_processo"):
                # Sem número não é uma linha de processo (ex: 'Nenhum resultado')
                continue

            monitoramento = None
            for celula in celulas:
                for filho in celula.find_all(attrs={"aria-label": True}):
                    rotulo = _clean(filho.get("aria-label"))
                    if "monitoramento" in rotulo.lower():
                        monitoramento = rotulo
                        break
                if monitoramento:
                    break

            registro["index"] = str(len(processos) + 1)
            registro["monitoramento"] = monitoramento
            registro.setdefault("partes", "")
            registro.setdefault("ultima_movimentacao", "")
            registro.setdefault("status", "")
            registro["resumo"] = " | ".join(
                f"{rotulo}: {registro[campo]}"
                for campo, rotulo in ORDEM_RESUMO
                if registro.get(campo)
            )

            processos.append(registro)

        if processos:
            break  # a primeira tabela com linhas válidas é a de resultados

    logger.info(f"Extração concluída: {len(processos)} processo(s) encontrado(s) na tabela.")
    return processos


def parse_page_summary(html_content: str) -> Dict[str, Any]:
    """
    Analisa o conteúdo HTML da página utilizando BeautifulSoup4 e extrai
    informações estruturadas gerais.
    """
    if not html_content:
        return {"error": "Conteúdo HTML vazio ou inválido."}

    soup = BeautifulSoup(html_content, "html.parser")
    page_title = soup.title.string.strip() if (soup.title and soup.title.string) else "Sem Título"
    headings = [h.get_text(strip=True) for tag in ["h1", "h2", "h3"] for h in soup.find_all(tag)]

    lawsuits = parse_lawsuits_table(html_content)

    return {
        "page_title": page_title,
        "headings": headings[:10],
        "total_processos": len(lawsuits),
        "processos": lawsuits
    }


def parse_movements_json(movements_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Trata e limpa o array JSON de movimentações/andamentos retornado pela API do Juridiq.
    Remove tags HTML de andamentos manuais e formata as datas em padrão legível.
    """
    if not isinstance(movements_list, list):
        return []

    parsed_movements = []
    for item in movements_list:
        raw_content = str(item.get("conteudo", ""))
        # Quebras e fim de parágrafo viram espaço ANTES de remover as tags —
        # sem isso '<p>A<br>B</p>' colapsaria em 'AB'.
        clean_content = re.sub(r'<\s*(br|/p|/div|/li)\s*/?\s*>', ' ', raw_content, flags=re.IGNORECASE)
        clean_content = re.sub(r'<[^>]+>', '', clean_content)
        clean_content = clean_content.replace("&nbsp;", " ").replace("\n", " ").strip()
        clean_content = re.sub(r'\s+', ' ', clean_content)

        raw_date = item.get("data", "")
        formatted_date = raw_date
        if "T" in raw_date:
            parts = raw_date.split("T")
            date_parts = parts[0].split("-")
            if len(date_parts) == 3:
                formatted_date = f"{date_parts[2]}/{date_parts[1]}/{date_parts[0]} {parts[1]}"

        origem = item.get("origin", "tribunal")
        usuario = item.get("user", "Sistema")
        cod_processo = item.get("codProcesso")

        parsed_movements.append({
            "id": item.get("id"),
            "data": formatted_date,
            "data_iso": raw_date,
            "conteudo": clean_content,
            "origem": "Manual" if origem == "manual" else "Tribunal",
            "usuario": usuario if origem == "manual" else None,
            "cod_processo": cod_processo
        })

    return parsed_movements


def parse_publications_json(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analisa o JSON do módulo de Publicações/Alertas do DJEN (Diário Eletrônico) retornado pelo Juridiq.
    Extrai número de processo, inteiro teor, partes, decisão e contadores de alertas não lidos.
    """
    if not isinstance(payload, dict):
        return {"error": "Payload inválido"}

    data_items = payload.get("data", [])
    summary = payload.get("summary", {})

    publications = []
    for item in data_items:
        content = item.get("content", "")

        # Extrair link do inteiro teor PJe se presente
        teor_match = re.search(r'Inteiro teor:\s*(https?://[^\s]+)', content)
        inteiro_teor_url = teor_match.group(1) if teor_match else None

        # Extrair órgão julgador se presente
        orgao_match = re.search(r'Orgao:\s*([^Data\n]+)', content)
        orgao = orgao_match.group(1).strip() if orgao_match else None

        publications.append({
            "id": item.get("id"),
            "titulo": item.get("title"),
            "numero_processo": item.get("processNumber"),
            "law_suit_id": item.get("lawSuitId"),
            "data_publicacao": item.get("publicationDate"),
            "criado_em": item.get("createdAt"),
            "lido": item.get("isRead", False),
            "descricao_curta": item.get("descriptionSmall"),
            "orgao": orgao,
            "inteiro_teor_url": inteiro_teor_url,
            "conteudo_completo": content
        })

    return {
        "total_resultados": payload.get("totalResults", 0),
        "total_paginas": payload.get("totalPages", 0),
        "alertas_nao_lidos": summary.get("unreadAlerts", 0),
        "publicacoes_nao_lidas": summary.get("unreadPublications", 0),
        "publicacoes": publications
    }


# ==========================================================================
# EXTRATO DE DADOS DA PÁGINA DE PROCESSO ABERTO (pages/processo_open.html)
# --------------------------------------------------------------------------
# A tela de detalhe do Juridiq é um app Next.js/Radix sem JSON embutido
# (__NEXT_DATA__ vem vazio) e com classes CSS geradas por hash (css-1sh1zvy),
# que mudam a cada build. Por isso a extração aqui é feita por ESTRUTURA e
# por RÓTULO (label -> valor), nunca por classe CSS.
# ==========================================================================

# id da aba (sufixo do id Radix) -> rótulo legível padrão
TAB_LABELS: Dict[str, str] = {
    "movements": "Andamentos",
    "publications": "Publicações",
    "files": "Arquivos",
    "attachments": "Apensos",
    "history": "Histórico",
    "finance": "Financeiro",
    "tasks": "Tarefas",
    "events-audiences": "Eventos e Audiências",
    "consultings": "CRM",
    "details": "Detalhes",
}

def _clean(text: Optional[str]) -> str:
    """Normaliza espaços/quebras que o Next.js insere no meio do texto renderizado."""
    if not text:
        return ""
    text = text.replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _clean_multiline(el) -> str:
    """
    Extrai texto preservando as quebras REAIS (<br> e blocos <p>/<li>) do editor
    rich-text. As quebras de indentação que o Next.js injeta dentro de um mesmo
    nó de texto são descartadas — só o marcador \\x01 vira nova linha.
    """
    if el is None:
        return ""

    for br in el.find_all("br"):
        br.replace_with("\x01")
    for block in el.find_all(["p", "li", "div"]):
        block.append("\x01")

    lines = [_clean(line) for line in el.get_text(" ").split("\x01")]
    return "\n".join([line for line in lines if line])


def _soup_for_extract(html_content: str) -> BeautifulSoup:
    """Prepara a árvore removendo ruído (scripts, estilos, ícones SVG)."""
    soup = BeautifulSoup(html_content, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    return soup


def _label_value(soup: BeautifulSoup, label: str) -> Optional[str]:
    """
    Localiza um rótulo (ex: 'Tribunal') e devolve o valor irmão dentro do
    mesmo container. Funciona nos dois layouts (mobile e desktop), que o
    Juridiq renderiza simultaneamente no DOM.
    """
    target = label.lower()
    for el in soup.find_all(["p", "span", "dt", "div", "label"]):
        if _clean(el.get_text()).lower() != target:
            continue

        parent = el.parent
        for _ in range(2):
            if parent is None:
                break
            full = _clean(parent.get_text(" "))
            if full.lower().startswith(target):
                value = _clean(full[len(target):])
                if value:
                    return value
            parent = parent.parent
    return None


def _first_match(soup: BeautifulSoup, pattern: re.Pattern, tags: Optional[List[str]] = None) -> Optional[str]:
    """Devolve o texto do primeiro elemento-folha cujo conteúdo casa com o padrão."""
    for el in soup.find_all(tags or ["p", "span", "div", "h1", "h2", "strong"]):
        text = _clean(el.get_text(" "))
        if text and pattern.match(text):
            return text
    return None


def _parse_money(text: Optional[str]) -> Optional[float]:
    """'R$ 2.276,09' -> 2276.09"""
    if not text:
        return None
    match = MONEY_REGEX.search(text)
    if not match:
        return None
    digits = match.group(0).replace("R$", "").strip().replace(".", "").replace(",", ".")
    try:
        return float(digits)
    except ValueError:
        return None


def _date_to_iso(date_br: str) -> Optional[str]:
    """'14/08/2026' -> '2026-08-14'"""
    parts = date_br.split("/")
    if len(parts) != 3:
        return None
    dia, mes, ano = parts
    return f"{ano}-{mes}-{dia}"


def _split_parties(titulo: str) -> Tuple[Optional[str], Optional[str]]:
    """'Autor × Réu' ou 'Autor X Réu' -> ('Autor', 'Réu')"""
    if not titulo:
        return None, None
    parts = re.split(r"\s+(?:×|x|X|vs\.?|VS)\s+", titulo, maxsplit=1)
    if len(parts) == 2:
        return _clean(parts[0]), _clean(parts[1])
    return _clean(titulo), None


def _extract_titulo(soup: BeautifulSoup) -> str:
    """Título 'Parte A × Parte B' — h1 (mobile) tem prioridade, h2 é fallback."""
    for tag in ["h1", "h2"]:
        for el in soup.find_all(tag):
            text = _clean(el.get_text(" "))
            if text and re.search(r"\s(?:×|x|X|vs\.?)\s", text):
                return text
    for el in soup.find_all(["h1", "h2"]):
        text = _clean(el.get_text(" "))
        if text:
            return text
    return ""


def _extract_assunto(soup: BeautifulSoup, titulo: str, ignore: List[str]) -> Optional[str]:
    """
    O assunto é a frase descritiva exibida logo abaixo do título
    (ex: 'Devolução de contribuições previdenciárias pagas além do teto').
    """
    ignore_set = {_clean(v).lower() for v in ignore if v}
    ignore_set.add(_clean(titulo).lower())

    heading = None
    for tag in ["h1", "h2"]:
        for el in soup.find_all(tag):
            if _clean(el.get_text(" ")) == titulo:
                heading = el
                break
        if heading:
            break

    candidates = []
    if heading is not None:
        node = heading
        for _ in range(3):
            if node is None:
                break
            candidates.extend(node.find_all_next(["p", "span"], limit=12))
            node = node.parent

    for el in candidates:
        text = _clean(el.get_text(" "))
        if not text or len(text) < 15 or len(text) > 300:
            continue
        low = text.lower()
        if low in ignore_set:
            continue
        if CNJ_REGEX.search(text) or MONEY_REGEX.search(text):
            continue
        if re.search(r"partes|grau|tribunal|identificador|filtrar|andamento", low):
            continue
        return text
    return None


# Papéis processuais usados para rotular as partes no popover "N partes envolvidas"
PAPEL_REGEX = re.compile(
    r"^(polo\s+(ativo|passivo)|autor(a|es|as)?|r[ée]us?|requerentes?|requerid[oa]s?|"
    r"reclamantes?|reclamad[oa]s?|exequentes?|executad[oa]s?|impetrantes?|impetrad[oa]s?|"
    r"apelantes?|apelad[oa]s?|agravantes?|agravad[oa]s?|embargantes?|embargad[oa]s?|"
    r"interessad[oa]s?|terceiro\s+interessado|v[íi]tima|advogad[oa]s?|procurador(a|es)?)\b",
    re.IGNORECASE,
)
DOC_REGEX = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
OAB_REGEX = re.compile(r"OAB[\s:/-]*[A-Z]{2}[\s:/-]*\d+", re.IGNORECASE)


def _leaf_texts(container) -> List[str]:
    """Textos das folhas do container, na ordem visual, já normalizados."""
    textos: List[str] = []
    for el in container.find_all(["p", "span", "div", "li", "strong", "a", "td"]):
        if el.find(["p", "span", "div", "li", "strong", "a", "td"]):
            continue
        texto = _clean(el.get_text(" "))
        if texto and len(texto) <= 200 and (not textos or textos[-1] != texto):
            textos.append(texto)
    return textos


def _extract_partes_detalhadas(
    soup: BeautifulSoup,
    polo_ativo: Optional[str],
    polo_passivo: Optional[str]
) -> List[Dict[str, Optional[str]]]:
    """
    Lê o detalhamento das partes que o Juridiq só renderiza depois do clique em
    'N partes envolvidas' (popover Radix). Se o popover estiver fechado no HTML
    capturado — como acontece na carga inicial da tela — devolve lista vazia.

    A leitura é posicional: uma linha de papel processual ('Autor', 'Réu',
    'Polo Passivo'...) passa a valer para os nomes seguintes; CPF/CNPJ e OAB
    encontrados são anexados à última parte identificada.
    """
    ancoras = [n for n in [polo_ativo, polo_passivo] if n]
    containers = soup.select(
        "[data-radix-popper-content-wrapper], [data-radix-popover-content], "
        "[role='menu'], [role='dialog'], [role='tooltip']"
    )

    for container in containers:
        texto_container = _clean(container.get_text(" "))
        if not texto_container:
            continue
        # Só aceita o bloco que realmente fala das partes deste processo
        if ancoras and not any(a.split()[0] in texto_container for a in ancoras if a.split()):
            continue

        partes: List[Dict[str, Optional[str]]] = []
        papel_atual: Optional[str] = None

        for linha in _leaf_texts(container):
            doc = DOC_REGEX.search(linha)
            oab = OAB_REGEX.search(linha)

            if PAPEL_REGEX.match(linha) and len(linha) <= 40 and not doc:
                papel_atual = linha
                continue

            if (doc or oab) and partes:
                if doc and not partes[-1]["documento"]:
                    partes[-1]["documento"] = doc.group(0)
                if oab and not partes[-1]["oab"]:
                    partes[-1]["oab"] = _clean(oab.group(0))
                continue

            # Nome de parte: precisa parecer nome próprio / razão social
            if len(linha) < 4 or not re.search(r"[A-Za-zÀ-ú]{3}", linha):
                continue
            if CNJ_REGEX.search(linha) or MONEY_REGEX.search(linha):
                continue
            if any(p["nome"].lower() == linha.lower() for p in partes):
                continue

            partes.append({
                "nome": linha,
                "papel": papel_atual,
                "documento": doc.group(0) if doc else None,
                "oab": _clean(oab.group(0)) if oab else None,
            })

        if partes:
            logger.info(f"Detalhamento de partes extraído do popover: {len(partes)} registro(s).")
            return partes

    return []


def _extract_classe(soup: BeautifulSoup) -> Dict[str, Optional[str]]:
    """
    Classe/procedimento judicial no formato 'Descrição (código)'.
    Ex: 'Procedimento do juizado especial cível (436)'.
    """
    pattern = re.compile(r"^(?P<desc>[A-ZÀ-Ú][^()]{5,150}?)\s*\((?P<cod>\d{2,5})\)$")
    for el in soup.find_all(["p", "span", "div"]):
        text = _clean(el.get_text(" "))
        match = pattern.match(text) if text else None
        if match:
            return {
                "texto": text,
                "descricao": _clean(match.group("desc")),
                "codigo": match.group("cod"),
            }
    return {"texto": None, "descricao": None, "codigo": None}


def _extract_status(soup: BeautifulSoup) -> Optional[str]:
    """Badge de situação: 'Processo Ativo', 'Processo Arquivado', etc."""
    pattern = re.compile(r"^Processo\s+[A-Za-zÀ-ú]+$")
    for el in soup.find_all(["p", "span", "div"]):
        text = _clean(el.get_text(" "))
        if text and pattern.match(text):
            return text
    return None


def _extract_graus(soup: BeautifulSoup) -> List[str]:
    """Todas as instâncias citadas na tela ('1º Grau', '2º Grau', ...)."""
    graus: List[str] = []
    for el in soup.find_all(["p", "span", "div"]):
        text = _clean(el.get_text(" "))
        if text and GRAU_REGEX.match(text) and text not in graus:
            graus.append(text)
    return graus


def _extract_monitoramento(soup: BeautifulSoup) -> Dict[str, Any]:
    """Lê o selo de monitoramento pelo aria-label do botão de validação."""
    for el in soup.find_all(attrs={"aria-label": True}):
        label = _clean(el.get("aria-label"))
        if "monitoramento" in label.lower() and "ver " not in label.lower():
            return {"ativo": "ativo" in label.lower(), "descricao": label}
    return {"ativo": None, "descricao": None}


def _extract_tabs(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    """
    Mapeia as abas do processo (Andamentos, Publicações, Financeiro...).
    Importante para a IA: aba com 'carregada=False' não teve o conteúdo
    renderizado no HTML capturado — o dado existe, mas exige clique.
    """
    tabs: Dict[str, Dict[str, Any]] = {}

    for trigger in soup.select("[role='tab']"):
        tab_id = (trigger.get("id") or "")
        key = tab_id.split("-trigger-")[-1] if "-trigger-" in tab_id else tab_id
        if not key:
            continue
        tabs[key] = {
            "id": key,
            "titulo": _clean(trigger.get_text(" ")) or TAB_LABELS.get(key, key),
            "ativa": trigger.get("data-state") == "active",
            "carregada": False,
            "tamanho_conteudo": 0,
        }

    for panel in soup.select("[role='tabpanel']"):
        panel_id = (panel.get("id") or "")
        key = panel_id.split("-content-")[-1] if "-content-" in panel_id else panel_id
        if not key:
            continue
        size = len(_clean(panel.get_text(" ")))
        entry = tabs.setdefault(key, {
            "id": key,
            "titulo": TAB_LABELS.get(key, key),
            "ativa": panel.get("data-state") == "active",
            "carregada": False,
            "tamanho_conteudo": 0,
        })
        entry["carregada"] = size > 0
        entry["tamanho_conteudo"] = size

    return list(tabs.values())


def _movement_group_container(date_p):
    """
    Sobe a partir do cabeçalho de data até o menor ancestral que contenha os
    andamentos daquele dia (blocos '.rich-text-editor').
    """
    node = date_p.parent
    for _ in range(6):
        if node is None:
            return None
        if node.select(".rich-text-editor"):
            return node
        node = node.parent
    return None


def _movement_entry_container(content_el, group):
    """Menor ancestral do conteúdo que também contenha o horário do andamento."""
    node = content_el.parent
    while node is not None and node is not group.parent:
        for p in node.find_all(["p", "span", "time"]):
            if TIME_REGEX.match(_clean(p.get_text(" "))):
                return node
        node = node.parent
    return content_el.parent


def parse_lawsuit_movements_html(html_content: str) -> List[Dict[str, Any]]:
    """
    Extrai a timeline de andamentos da aba 'Andamentos' do processo aberto.

    Cada grupo de data ('14/08/2026 7h') contém um ou mais andamentos, cada um
    com horário, instância, conteúdo e — quando manual — autor e visibilidade.
    """
    soup = _soup_for_extract(html_content)
    movimentos: List[Dict[str, Any]] = []
    vistos = set()

    date_headers = [
        p for p in soup.find_all(["p", "span", "h3", "div"])
        if DATE_REGEX.match(_clean(p.get_text(" "))) and len(_clean(p.get_text(" "))) <= 40
    ]

    for date_p in date_headers:
        header_text = _clean(date_p.get_text(" "))
        match = DATE_REGEX.match(header_text)
        if not match:
            continue
        data_br = match.group(1)
        idade = _clean(match.group(2)) or None

        group = _movement_group_container(date_p)
        if group is None:
            continue

        for content_el in group.select(".rich-text-editor"):
            entry = _movement_entry_container(content_el, group)
            conteudo = _clean_multiline(content_el)
            if not conteudo:
                continue

            hora = None
            instancia = None
            for el in entry.find_all(["p", "span", "div", "time"]):
                text = _clean(el.get_text(" "))
                if not text:
                    continue
                if hora is None and TIME_REGEX.match(text):
                    hora = text
                elif instancia is None and GRAU_REGEX.match(text):
                    instancia = text
                if hora and instancia:
                    break

            # Autor/visibilidade ficam fora do bloco do horário: sobe enquanto o
            # ancestral ainda envolver UM único andamento, para não capturar o
            # "Criado por" do andamento vizinho do mesmo dia.
            scope = entry
            node = entry
            for _ in range(3):
                node = node.parent
                if node is None or len(node.select(".rich-text-editor")) != 1:
                    break
                scope = node

            criado_por = None
            somente_interno = False
            for p in scope.find_all(["p", "span", "button"]):
                text = _clean(p.get_text(" "))
                if not text:
                    continue
                if criado_por is None and text.lower().startswith("criado por"):
                    autor = re.sub(r"^criado por\s*-?\s*", "", text, flags=re.IGNORECASE)
                    criado_por = _clean(autor) or None
                elif text.lower() == "somente interno":
                    somente_interno = True

            chave = (data_br, hora, conteudo[:120])
            if chave in vistos:
                continue
            vistos.add(chave)

            data_iso = _date_to_iso(data_br)
            movimentos.append({
                "ordem": len(movimentos) + 1,
                "data": data_br,
                "data_iso": data_iso,
                "hora": hora,
                "datahora_iso": f"{data_iso}T{hora}:00" if (data_iso and hora) else data_iso,
                "ha": idade,
                "instancia": instancia,
                "conteudo": conteudo,
                "origem": "Manual" if criado_por else "Tribunal",
                "criado_por": criado_por,
                "somente_interno": somente_interno,
            })

    logger.info(f"Timeline extraída: {len(movimentos)} andamento(s).")
    return movimentos


def parse_lawsuit_detail(html_content: str) -> Dict[str, Any]:
    """
    Gera o EXTRATO ESTRUTURADO completo da página de um processo aberto
    no Juridiq (tela 'Processo | Juridiq' / rota /law-suits).

    Retorna dados de cabeçalho (número CNJ, partes, tribunal, classe, valor da
    causa, identificador único, status, monitoramento), o mapa de abas e a
    timeline de andamentos — tudo pronto para ser lido por um LLM.
    """
    if not html_content:
        return {"sucesso": False, "erro": "Conteúdo HTML vazio ou inválido."}

    soup = _soup_for_extract(html_content)
    page_title = _clean(soup.title.get_text()) if soup.title else None
    full_text = soup.get_text(" ")

    avisos: List[str] = []

    # ---------- Número CNJ ----------
    numero = None
    breadcrumb = soup.select_one("nav[aria-label='breadcrumb'] [aria-current='page']")
    if breadcrumb:
        numero = _clean(breadcrumb.get_text(" "))
    if not numero or not CNJ_REGEX.search(numero):
        cnj_match = CNJ_REGEX.search(full_text)
        numero = cnj_match.group(0) if cnj_match else None
    if not numero:
        avisos.append("Número CNJ não localizado — a página pode não ser um detalhe de processo.")

    # ---------- Cabeçalho por rótulo ----------
    tribunal = _label_value(soup, "Tribunal")
    valor_texto = _label_value(soup, "Valor da causa")
    if not valor_texto:
        match = MONEY_REGEX.search(full_text)
        valor_texto = match.group(0) if match else None
    identificador = _label_value(soup, "Identificador único") or _label_value(soup, "Identificador Único")
    partes_texto = _label_value(soup, "Partes envolvidas")
    if not partes_texto:
        match = re.search(r"(\d+)\s+partes?\s+envolvidas?", full_text, re.IGNORECASE)
        partes_texto = match.group(0) if match else None

    total_partes = None
    if partes_texto:
        match = re.search(r"\d+", partes_texto)
        total_partes = int(match.group(0)) if match else None

    titulo = _extract_titulo(soup)
    polo_ativo, polo_passivo = _split_parties(titulo)
    partes_detalhadas = _extract_partes_detalhadas(soup, polo_ativo, polo_passivo)
    classe = _extract_classe(soup)
    status = _extract_status(soup)
    graus = _extract_graus(soup)
    monitoramento = _extract_monitoramento(soup)
    assunto = _extract_assunto(
        soup, titulo,
        ignore=[tribunal, valor_texto, identificador, partes_texto, classe.get("texto"), status, numero],
    )

    tabs = _extract_tabs(soup)
    andamentos = parse_lawsuit_movements_html(html_content)

    if total_partes and not partes_detalhadas:
        avisos.append(
            f"O processo tem {total_partes} parte(s), mas o detalhamento (nomes/documentos) não estava "
            "aberto no HTML capturado — é preciso clicar em 'partes envolvidas' antes de capturar."
        )

    nao_carregadas = [t["titulo"] for t in tabs if not t["carregada"]]
    if nao_carregadas:
        avisos.append(
            "Abas não renderizadas no HTML capturado (exigem clique para carregar): "
            + ", ".join(nao_carregadas)
        )
    if not andamentos:
        avisos.append("Nenhum andamento encontrado — verifique se a aba 'Andamentos' estava aberta.")

    datas = [m["data_iso"] for m in andamentos if m.get("data_iso")]
    resumo_movs = {
        "total": len(andamentos),
        "primeiro_iso": min(datas) if datas else None,
        "ultimo_iso": max(datas) if datas else None,
        "manuais": sum(1 for m in andamentos if m["origem"] == "Manual"),
        "do_tribunal": sum(1 for m in andamentos if m["origem"] == "Tribunal"),
        "somente_internos": sum(1 for m in andamentos if m["somente_interno"]),
        "itens": andamentos,
    }

    return {
        "sucesso": True,
        "fonte": {
            "sistema": "Juridiq",
            "tela": "Detalhe do processo",
            "titulo_pagina": page_title,
        },
        "processo": {
            "numero_cnj": numero,
            "identificador_unico": identificador,
            "status": status,
            "grau_principal": graus[0] if graus else None,
            "graus": graus,
            "monitoramento": monitoramento,
            "titulo": titulo or None,
            "polo_ativo": polo_ativo,
            "polo_passivo": polo_passivo,
            "assunto": assunto,
            "classe_judicial": classe,
            "tribunal": tribunal,
            "total_partes": total_partes,
            "partes_texto": partes_texto,
            "partes_detalhadas": partes_detalhadas,
            "valor_causa": {
                "texto": valor_texto,
                "valor": _parse_money(valor_texto),
                "moeda": "BRL",
            },
        },
        "abas": tabs,
        "andamentos": resumo_movs,
        "avisos": avisos,
    }


def build_lawsuit_ai_extract(data: Dict[str, Any], max_andamentos: int = 0) -> str:
    """
    Converte o extrato estruturado em texto Markdown compacto e autoexplicativo,
    no formato ideal para ser enviado como contexto a um LLM.

    max_andamentos = 0 significa 'todos'.
    """
    if not data or not data.get("sucesso"):
        return f"# Extrato indisponível\n\n{data.get('erro', 'Falha ao processar o HTML.') if data else 'Sem dados.'}"

    proc = data.get("processo", {})
    movs = data.get("andamentos", {})
    itens: List[Dict[str, Any]] = movs.get("itens", [])
    valor = proc.get("valor_causa", {}) or {}
    classe = proc.get("classe_judicial", {}) or {}
    monit = proc.get("monitoramento", {}) or {}

    lines: List[str] = []
    lines.append(f"# Processo {proc.get('numero_cnj') or '(número não identificado)'}")
    lines.append("")
    lines.append("## Identificação")
    lines.append(f"- Número CNJ: {proc.get('numero_cnj') or '-'}")
    lines.append(f"- Identificador interno (Juridiq): {proc.get('identificador_unico') or '-'}")
    lines.append(f"- Situação: {proc.get('status') or '-'}")
    lines.append(f"- Instância: {proc.get('grau_principal') or '-'}")
    lines.append(f"- Tribunal: {proc.get('tribunal') or '-'}")
    lines.append(f"- Classe/procedimento: {classe.get('descricao') or '-'}"
                 + (f" (código {classe['codigo']})" if classe.get("codigo") else ""))
    lines.append(f"- Assunto: {proc.get('assunto') or '-'}")
    lines.append(f"- Valor da causa: {valor.get('texto') or '-'}")
    if monit.get("descricao"):
        lines.append(f"- Monitoramento: {'ativo' if monit.get('ativo') else 'indefinido'} — {monit['descricao']}")
    lines.append("")

    lines.append("## Partes")
    lines.append(f"- Polo ativo: {proc.get('polo_ativo') or '-'}")
    lines.append(f"- Polo passivo: {proc.get('polo_passivo') or '-'}")
    lines.append(f"- Total de partes envolvidas: {proc.get('total_partes') if proc.get('total_partes') is not None else '-'}")
    for parte in proc.get("partes_detalhadas") or []:
        detalhes = [d for d in [parte.get("papel"), parte.get("documento"), parte.get("oab")] if d]
        sufixo = f" ({', '.join(detalhes)})" if detalhes else ""
        lines.append(f"  - {parte.get('nome')}{sufixo}")
    lines.append("")

    lines.append("## Resumo da movimentação")
    lines.append(f"- Andamentos capturados: {movs.get('total', 0)}")
    lines.append(f"- Período: {movs.get('primeiro_iso') or '-'} a {movs.get('ultimo_iso') or '-'}")
    lines.append(f"- Origem: {movs.get('do_tribunal', 0)} do tribunal, {movs.get('manuais', 0)} manuais "
                 f"({movs.get('somente_internos', 0)} marcados como somente interno)")
    if itens:
        ultimo = itens[0]
        lines.append(f"- Último andamento: {ultimo.get('data')} {ultimo.get('hora') or ''} — "
                     f"{ultimo.get('conteudo', '').splitlines()[0]}")
    lines.append("")

    lines.append("## Andamentos (do mais recente para o mais antigo)")
    subset = itens if max_andamentos <= 0 else itens[:max_andamentos]
    for mov in subset:
        cabecalho = f"{mov.get('data')} {mov.get('hora') or ''}".strip()
        etiquetas = [mov.get("instancia")] if mov.get("instancia") else []
        etiquetas.append(mov.get("origem"))
        if mov.get("criado_por"):
            etiquetas.append(f"por {mov['criado_por']}")
        if mov.get("somente_interno"):
            etiquetas.append("somente interno")
        conteudo = " / ".join([l for l in mov.get("conteudo", "").splitlines() if l])
        lines.append(f"{mov.get('ordem')}. [{cabecalho}] ({', '.join([e for e in etiquetas if e])}) {conteudo}")
    if max_andamentos > 0 and len(itens) > max_andamentos:
        lines.append(f"... (+{len(itens) - max_andamentos} andamentos mais antigos omitidos)")
    lines.append("")

    abas = data.get("abas", [])
    if abas:
        carregadas = [a["titulo"] for a in abas if a.get("carregada")]
        pendentes = [a["titulo"] for a in abas if not a.get("carregada")]
        lines.append("## Abas do processo")
        lines.append(f"- Com dados neste extrato: {', '.join(carregadas) or 'nenhuma'}")
        lines.append(f"- Sem dados capturados (exigem abrir a aba no site): {', '.join(pendentes) or 'nenhuma'}")
        lines.append("")

    avisos = data.get("avisos", [])
    if avisos:
        lines.append("## Observações para a IA")
        for aviso in avisos:
            lines.append(f"- {aviso}")
        lines.append("")

    return "\n".join(lines).strip()


# Segmentos do Judiciário conforme a numeração CNJ (posição J do número)
SEGMENTOS_CNJ = {
    "1": "Supremo Tribunal Federal",
    "2": "Conselho Nacional de Justiça",
    "3": "Superior Tribunal de Justiça",
    "4": "Justiça Federal",
    "5": "Justiça do Trabalho",
    "6": "Justiça Eleitoral",
    "7": "Justiça Militar da União",
    "8": "Justiça Estadual",
    "9": "Justiça Militar Estadual",
}

# Código do tribunal (posição TR) quando o segmento é estadual ou militar estadual
UF_POR_CODIGO = {
    "01": "AC", "02": "AL", "03": "AP", "04": "AM", "05": "BA", "06": "CE",
    "07": "DF", "08": "ES", "09": "GO", "10": "MA", "11": "MT", "12": "MS",
    "13": "MG", "14": "PA", "15": "PB", "16": "PR", "17": "PE", "18": "PI",
    "19": "RJ", "20": "RN", "21": "RS", "22": "RO", "23": "RR", "24": "SC",
    "25": "SE", "26": "SP", "27": "TO",
}


def decodificar_cnj(numero: str) -> Dict[str, Optional[str]]:
    """
    Extrai ano, segmento da Justiça e tribunal do próprio número CNJ
    (NNNNNNN-DD.AAAA.J.TR.OOOO).

    Serve para desambiguar processos sem precisar de colunas extras na tabela:
    'de que ano é?' e 'é federal ou estadual?' são perguntas que o número
    sozinho já sabe responder.
    """
    match = CNJ_REGEX.search(numero or "")
    if not match:
        return {"ano": None, "justica": None, "tribunal": None}

    partes = match.group(0).split(".")
    ano, segmento, tr = partes[1], partes[2], partes[3]
    justica = SEGMENTOS_CNJ.get(segmento)

    if segmento == "4":
        tribunal = f"TRF{int(tr)}"
    elif segmento == "5":
        tribunal = f"TRT{int(tr)}"
    elif segmento in ("8", "9"):
        uf = UF_POR_CODIGO.get(tr)
        tribunal = f"TJ{uf}" if uf else None
    else:
        tribunal = justica

    return {"ano": ano, "justica": justica, "tribunal": tribunal}


def remover_andamentos_internos(dados: Dict[str, Any]) -> Dict[str, Any]:
    """
    Remove da timeline os andamentos marcados como 'Somente interno' e recalcula
    os contadores e o período.

    Anotação interna do escritório não é conteúdo de cliente. Filtrar aqui — e
    não só instruir o modelo a ignorá-las — garante que elas nunca cheguem ao
    contexto de um agente que fala com o cliente final.
    """
    andamentos = dados.get("andamentos") or {}
    itens = andamentos.get("itens", [])
    visiveis = [m for m in itens if not m.get("somente_interno")]

    if len(visiveis) == len(itens):
        return dados

    for ordem, mov in enumerate(visiveis, 1):
        mov["ordem"] = ordem
    datas = [m["data_iso"] for m in visiveis if m.get("data_iso")]

    andamentos.update({
        "itens": visiveis,
        "total": len(visiveis),
        "primeiro_iso": min(datas) if datas else None,
        "ultimo_iso": max(datas) if datas else None,
        "manuais": sum(1 for m in visiveis if m.get("origem") == "Manual"),
        "do_tribunal": sum(1 for m in visiveis if m.get("origem") == "Tribunal"),
        "somente_internos": 0,
    })
    logger.info(f"{len(itens) - len(visiveis)} andamento(s) interno(s) removido(s) do extrato.")
    return dados


def extract_lawsuit_for_ai(html_content: str, max_andamentos: int = 0) -> Dict[str, Any]:
    """
    Ponto de entrada único: recebe o HTML da página do processo aberto e
    devolve o extrato em duas representações complementares.

    - 'dados': JSON estruturado (para banco, API, regras de negócio)
    - 'extrato_texto': Markdown pronto para o prompt de um LLM
    """
    dados = parse_lawsuit_detail(html_content)
    return {
        "dados": dados,
        "extrato_texto": build_lawsuit_ai_extract(dados, max_andamentos=max_andamentos),
    }
