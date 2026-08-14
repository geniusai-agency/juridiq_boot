import logging
import re
from typing import Dict, Any, Optional, List, Union
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger("JuridiqScraper")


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


def parse_lawsuits_table(html_content: str) -> List[Dict[str, str]]:
    """
    Módulo utilizando BeautifulSoup4 para parsear o HTML capturado e extrair
    os dados estruturados dos processos.
    """
    if not html_content:
        logger.warning("HTML fornecido está vazio.")
        return []

    soup = BeautifulSoup(html_content, "html.parser")
    processos: List[Dict[str, str]] = []

    rows = soup.select("table tr")
    if not rows:
        div_rows = soup.select("[role='row'], .table-row, tr")
        if div_rows:
            rows = div_rows

    if rows and (rows[0].find("th") or "thead" in str(rows[0].parent.name).lower()):
        rows = rows[1:]

    for idx, row in enumerate(rows):
        cols = [c.get_text(separator=" ", strip=True) for c in row.select("td, [role='gridcell']")]
        if not cols:
            continue

        raw_summary = " | ".join([c for c in cols if c])

        partes = cols[1] if len(cols) > 1 else cols[0]
        numero_processo = cols[2] if len(cols) > 2 else (cols[1] if len(cols) > 1 else cols[0])
        ultima_movimentacao = cols[3] if len(cols) > 3 else ""
        status = cols[4] if len(cols) > 4 else (cols[-1] if len(cols) > 0 else "")

        processos.append({
            "index": str(idx + 1),
            "partes": partes,
            "numero_processo": numero_processo,
            "ultima_movimentacao": ultima_movimentacao,
            "status": status,
            "resumo": raw_summary
        })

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
