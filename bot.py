import os
import re
import logging
from typing import Optional, Dict, Any, List, Union
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, Playwright, Browser, BrowserContext, Page

from auth import get_env_credentials, is_session_valid
from scraper import (
    search_lawsuit_playwright,
    parse_lawsuits_table,
    apply_combined_filters,
    extract_lawsuit_for_ai,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("JuridiqBot")


def get_patch_js_code() -> str:
    """Carrega o script JS unescaped puro diretamente do arquivo scratch/patch_juridiq.js."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    patch_path = os.path.join(base_dir, "scratch", "patch_juridiq.js")
    if os.path.exists(patch_path):
        with open(patch_path, "r", encoding="utf-8") as f:
            return f.read()
    return ""


class JuridiqBot:
    _instance: Optional["JuridiqBot"] = None

    def __init__(self):
        self.playwright: Optional[Playwright] = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.is_initialized: bool = False

    @classmethod
    def get_instance(cls) -> "JuridiqBot":
        """Retorna a instância Singleton do gerenciador do Bot."""
        if cls._instance is None:
            cls._instance = JuridiqBot()
        return cls._instance

    def _click_search_trigger(self, page: Page):
        """Aciona o botão de pesquisa na barra superior se disponível."""
        try:
            search_trigger = page.locator("button:has-text('Faça uma pesquisa'), span:has-text('Faça uma pesquisa')")
            if search_trigger.count() > 0 and search_trigger.first.is_visible():
                logger.info("Clicando no elemento 'Faça uma pesquisa' na barra superior do Juridiq...")
                search_trigger.first.click(force=True)
                page.wait_for_timeout(500)
        except Exception as e:
            logger.debug(f"Aviso ao clicar em 'Faça uma pesquisa': {e}")

    def ensure_page_open(self, headless: bool = False, force_refresh: bool = False) -> Page:
        """
        Garante que o navegador visível (headless=False por padrão) e a página principal (/law-suits) estejam abertos.
        Se a aba já estiver aberta e ativa, reaproveita a janela aberta sem fechar o site.
        """
        email, password, login_url, home_url, env_headless, session_file = get_env_credentials()
        # Garantir janela visível na tela
        use_headless = True if headless is True else False

        # PASSO 1: Verificar se a página já está aberta e respondendo na home
        if self.page and not self.page.is_closed():
            try:
                current_url = self.page.url
                if "sign-in" not in current_url and "login" not in current_url:
                    logger.info("Aba do navegador visível já está aberta na página principal! Trazendo para o primeiro plano...")
                    try:
                        self.page.bring_to_front()
                    except Exception:
                        pass
                    self._click_search_trigger(self.page)
                    return self.page
            except Exception as e:
                logger.warning(f"Aba do navegador visível não respondeu: {e}")

        # PASSO 2: Inicializar o navegador em modo visível
        logger.info(f"Abrindo janela do navegador Chromium na tela (Headless: {use_headless})...")
        if not self.playwright:
            self.playwright = sync_playwright().start()

        if not self.browser or not self.browser.is_connected():
            self.browser = self.playwright.chromium.launch(
                headless=use_headless,
                args=["--start-maximized"]
            )

        # PASSO 3: Tentar carregar sessão salva em disco
        if os.path.exists(session_file) and not force_refresh:
            logger.info(f"Carregando sessão de disco ({session_file}) e abrindo janela visível...")
            self.context = self.browser.new_context(
                storage_state=session_file,
                viewport={"width": 1280, "height": 800},
                locale="pt-BR"
            )
            patch_code = get_patch_js_code()
            if patch_code:
                self.context.add_init_script(patch_code)
            self.page = self.context.new_page()
            self.page.on("pageerror", lambda err: logger.warning(f"Erro JS capturado do site Juridiq: {err}"))
            
            if is_session_valid(self.page, home_url):
                logger.info("Sessão válida! O navegador está aberto e visível na página de processos.")
                self.is_initialized = True
                try:
                    self.page.bring_to_front()
                except Exception:
                    pass
                self._click_search_trigger(self.page)
                return self.page
            else:
                logger.info("Sessão salva expirou. Fechando contexto antigo e efetuando novo login visível...")
                self.context.close()

        # PASSO 4: Efutuar novo login visível
        logger.info("Realizando login via formulário na janela aberta...")
        self.context = self.browser.new_context(
            viewport={"width": 1280, "height": 800},
            locale="pt-BR"
        )
        if patch_code:
            self.context.add_init_script(patch_code)
        self.page = self.context.new_page()
        self.page.on("pageerror", lambda err: logger.warning(f"Erro JS capturado do site Juridiq: {err}"))

        logger.info(f"Navegando para página de login: {login_url}...")
        self.page.goto(login_url, wait_until="domcontentloaded")

        email_selectors = ["input[name='email']", "input[type='email']", "input[id='email']", "input[placeholder*='e-mail' i]"]
        pass_selectors = ["input[name='password']", "input[type='password']", "input[id='password']", "input[placeholder*='senha' i]"]

        email_field = next((sel for sel in email_selectors if self.page.is_visible(sel)), None)
        pass_field = next((sel for sel in pass_selectors if self.page.is_visible(sel)), None)

        if not email_field or not pass_field:
            raise Exception("Campos de login não localizados na página.")

        self.page.fill(email_field, email)
        self.page.fill(pass_field, password)

        submit_selectors = ["button[type='submit']", "button:has-text('Entrar')", "button:has-text('Sign in')"]
        submit_btn = next((sel for sel in submit_selectors if self.page.is_visible(sel)), None)
        if submit_btn:
            self.page.click(submit_btn)
        else:
            self.page.press(pass_field, "Enter")

        self.page.wait_for_timeout(4000)
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass

        self.context.storage_state(path=session_file)
        logger.info(f"Novo login concluído! O navegador continuará aberto e visível em {home_url}.")
        self.is_initialized = True
        self._click_search_trigger(self.page)
        return self.page

    def buscar_processo(
        self,
        numero_busca: Optional[Union[str, List[str]]] = None,
        headless: bool = False,
        tipo_busca: Optional[str] = None,
        filters: Optional[Dict[str, str]] = None
    ) -> List[Dict[str, str]]:
        """
        Executa a busca por item único, lista de múltiplos itens ou FILTROS COMBINADOS SIMULTÂNEOS na janela VISÍVEL.
        """
        page = self.ensure_page_open(headless=headless)
        _, _, _, home_url, _, _ = get_env_credentials()

        if "law-suits" not in page.url or page.url.rstrip("/").split("/")[-1] != "law-suits":
            logger.info(f"Navegando para o painel principal de processos ({home_url})...")
            page.goto(home_url, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)

        # Caso 1: Se uma lista de múltiplos termos for enviada (ex: ["0000603...", "8009188..."])
        if isinstance(numero_busca, list):
            logger.info(f"Executando busca em LOTE para {len(numero_busca)} item(ns)...")
            todos_resultados = []
            for idx, termo in enumerate(numero_busca, 1):
                logger.info(f"[{idx}/{len(numero_busca)}] Processando busca em lote para: '{termo}'...")
                if search_lawsuit_playwright(page, termo, tipo_busca=tipo_busca):
                    html_content = page.content()
                    res = parse_lawsuits_table(html_content)
                    todos_resultados.extend(res)
                    page.wait_for_timeout(1000)
            return todos_resultados

        # Caso 2: Se filtros combinados simultâneos forem enviados (ex: {"responsavel": "Denice", "tribunal": "TJBA"})
        if filters and len(filters) > 0:
            logger.info(f"Executando busca por FILTROS COMBINADOS: {filters}...")
            if apply_combined_filters(page, filters):
                html_content = page.content()
                resultados = parse_lawsuits_table(html_content)
                logger.info(f"Busca por filtros combinados concluída! {len(resultados)} resultado(s) extraído(s).")
                return resultados
            return []

        # Caso 3: Termo único padrão
        if numero_busca:
            logger.info(f"Executando busca pelo termo '{numero_busca}' (Tipo: {tipo_busca or 'Autodetectar'}) na janela aberta...")
            if search_lawsuit_playwright(page, str(numero_busca), tipo_busca=tipo_busca):
                html_content = page.content()
                resultados = parse_lawsuits_table(html_content)
                logger.info(f"Busca concluída! {len(resultados)} resultado(s) extraído(s). A janela do site permanece VISÍVEL.")
                return resultados

        return []

    def _localizar_linha_processo(self, numero_processo: Optional[str]):
        """
        Devolve o Locator da LINHA da tabela correspondente ao processo pedido.
        Sem número informado (ou sem correspondência), cai na primeira linha.
        """
        page = self.page
        linhas = page.locator("table tbody tr")

        if numero_processo:
            alvo = linhas.filter(has_text=numero_processo)
            if alvo.count() > 0:
                logger.info(f"Linha do processo '{numero_processo}' localizada na tabela de resultados.")
                return alvo.first
            # Alguns tribunais exibem o número sem máscara: tenta só os dígitos
            digitos = re.sub(r"\D", "", numero_processo)
            if digitos:
                alvo = linhas.filter(has_text=re.compile(re.escape(digitos)))
                if alvo.count() > 0:
                    logger.info("Linha localizada pela comparação apenas por dígitos do número.")
                    return alvo.first
            logger.warning(
                f"Nenhuma linha com o número '{numero_processo}'. Usando a primeira linha da tabela."
            )

        return linhas.first if linhas.count() > 0 else None

    def _aguardar_tela_processo(self, numero_processo: Optional[str] = None, timeout: int = 15000) -> bool:
        """
        Confirma que a tela de DETALHE do processo realmente abriu, em vez de
        apenas esperar um tempo fixo. O sinal mais confiável é a barra de abas
        (Andamentos/Publicações/Financeiro), que só existe no detalhe.
        """
        page = self.page
        try:
            page.wait_for_selector("[role='tab']", timeout=timeout)
        except Exception:
            logger.warning("Barra de abas do processo não apareceu no tempo esperado.")
            return False

        # A timeline é a aba padrão: espera o primeiro andamento renderizar.
        try:
            page.wait_for_selector(".rich-text-editor", timeout=6000)
        except Exception:
            logger.info("Nenhum andamento renderizado (processo pode não ter movimentações).")

        if numero_processo:
            try:
                conteudo = page.locator("body").inner_text(timeout=3000)
                if numero_processo not in conteudo and re.sub(r"\D", "", numero_processo) not in re.sub(r"\D", "", conteudo):
                    logger.warning(f"Tela aberta não exibe o número '{numero_processo}'.")
            except Exception:
                pass

        logger.info("Tela de detalhe do processo confirmada.")
        return True

    def _expandir_partes(self) -> bool:
        """
        Abre o popover 'N partes envolvidas' para que os nomes/qualificações das
        partes entrem no HTML capturado — eles não são renderizados até o clique.
        """
        page = self.page
        try:
            botao = page.locator("button:has-text('partes envolvidas'), button:has-text('partes')").first
            if botao.count() == 0 or not botao.is_visible():
                return False

            logger.info("Expandindo o detalhamento das partes envolvidas...")
            botao.click(force=True)
            page.wait_for_timeout(900)
            return True
        except Exception as e:
            logger.debug(f"Não foi possível expandir as partes envolvidas: {e}")
            return False

    def abrir_detalhes_processo(self, numero_processo: Optional[str] = None, timeout: int = 15000) -> bool:
        """
        Executa o fluxo de abertura de processo:
        1. Localiza a LINHA do processo pedido e clica no seu menu '...'.
        2. Injeta e executa o script JS de patch do Webpack no navegador.
        3. Clica na opção 'Visualizar' no menu de ações.
        4. Aguarda a tela de detalhe confirmar que carregou (barra de abas).
        """
        if not self.page or self.page.is_closed():
            logger.warning("Página do navegador não está ativa.")
            return False

        page = self.page
        try:
            # PASSO 1: Clicar no botão '...' da linha CORRETA (não mais sempre a primeira)
            linha = self._localizar_linha_processo(numero_processo)
            menu_btn = None

            if linha is not None:
                for sel in [
                    "button[aria-label*='menu de ações']",
                    "button[data-onboarding='row-actions']",
                    "button:has(svg.lucide-ellipsis)",
                    "button:has(svg)",
                ]:
                    loc = linha.locator(sel).last
                    if loc.count() > 0 and loc.is_visible():
                        menu_btn = loc
                        break

            if menu_btn is None:
                for sel in [
                    "button[aria-label*='menu de ações']",
                    "button[data-onboarding='row-actions']",
                    "table tbody tr:first-child button:has(svg.lucide-ellipsis)",
                    "table tbody tr:first-child button:has(svg)",
                ]:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        menu_btn = loc
                        break

            if menu_btn:
                logger.info("Passo 1: Clicando no menu de ações (...) da linha do processo...")
                menu_btn.click(force=True)
                page.wait_for_timeout(800)

                # PASSO 2: Injetar e executar o script de patch no navegador ANTES de clicar em Visualizar
                try:
                    logger.info("Passo 2: Injetando e executando o script de patch no navegador...")
                    patch_code = get_patch_js_code()
                    if patch_code:
                        res_eval = page.evaluate(patch_code)
                        logger.info("Script JS de patch executado com sucesso no navegador!")
                    else:
                        logger.warning("Arquivo de patch JS não encontrado.")

                    logger.info("Aguardando 2 segundos com o patch aplicado antes de clicar em Visualizar...")
                    page.wait_for_timeout(2000)
                except Exception as ex_eval:
                    logger.warning(f"Aviso ao executar evaluate do patch JS: {ex_eval}")

                # PASSO 3: Clicar na opção 'Visualizar' (PRIMEIRA OPÇÃO DO MENU)
                vis_selectors = [
                    "[role='menuitem']:has-text('Visualizar')",
                    "div[role='menuitem']:has-text('Visualizar')",
                    "button[role='menuitem']:has-text('Visualizar')",
                    "[role='menu'] [role='menuitem']:first-child",
                    "[role='menuitem']:first-child"
                ]
                vis_btn = None
                for sel in vis_selectors:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        vis_btn = loc
                        break

                if vis_btn:
                    logger.info("Passo 3: Clicando no primeiro item do menu de ações ('Visualizar')...")
                    vis_btn.click(force=True)
                    if self._aguardar_tela_processo(numero_processo, timeout=timeout):
                        return True
                else:
                    logger.warning("Opção 'Visualizar' não foi encontrada. Clicando no primeiro [role='menuitem']...")
                    first_item = page.locator("[role='menuitem']").first
                    if first_item.count() > 0 and first_item.is_visible():
                        first_item.click(force=True)
                        if self._aguardar_tela_processo(numero_processo, timeout=timeout):
                            return True

            # Estratégia de Reserva (Fallback): Clicar diretamente no link do número do processo
            if numero_processo:
                try:
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(300)
                except Exception:
                    pass

                proc_btn = page.locator(
                    f"button:has-text('{numero_processo}'), span:has-text('{numero_processo}'), a:has-text('{numero_processo}')"
                ).first
                if proc_btn.count() > 0 and proc_btn.is_visible():
                    logger.info(f"Fallback: Clicando diretamente no texto do processo '{numero_processo}'...")
                    proc_btn.click(force=True)
                    if self._aguardar_tela_processo(numero_processo, timeout=timeout):
                        return True

            logger.warning("Fluxo de abertura terminou sem confirmar a tela de detalhe do processo.")
            return False
        except Exception as e:
            logger.warning(f"Erro ao executar o fluxo de abertura do processo: {e}")
            return False

    def extrair_extrato_processo(
        self,
        max_andamentos: int = 0,
        salvar_html: Optional[str] = None,
        expandir_partes: bool = True
    ) -> Dict[str, Any]:
        """
        Captura o HTML da tela de processo aberto e devolve o EXTRATO para IA
        (JSON estruturado + texto Markdown).

        Pré-requisito: 'abrir_detalhes_processo' já executado, com a tela de
        detalhe visível. A aba 'Andamentos' é a padrão do Juridiq, então a
        timeline vem junto sem cliques adicionais; já o detalhamento das partes
        só entra no DOM depois do clique feito por '_expandir_partes'.
        """
        if not self.page or self.page.is_closed():
            return {"sucesso": False, "erro": "Página do navegador não está ativa."}

        try:
            if expandir_partes:
                self._expandir_partes()

            self.page.wait_for_timeout(800)
            html_content = self.page.content()

            if expandir_partes:
                # Fecha o popover para não deixar a tela travada para o próximo uso
                try:
                    self.page.keyboard.press("Escape")
                except Exception:
                    pass

            if salvar_html:
                with open(salvar_html, "w", encoding="utf-8") as f:
                    f.write(html_content)
                logger.info(f"HTML da tela de processo salvo em: {salvar_html}")

            extrato = extract_lawsuit_for_ai(html_content, max_andamentos=max_andamentos)
            dados = extrato.get("dados", {})
            numero = (dados.get("processo") or {}).get("numero_cnj")
            total = (dados.get("andamentos") or {}).get("total", 0)
            logger.info(f"Extrato gerado para o processo {numero} com {total} andamento(s).")

            extrato["sucesso"] = bool(dados.get("sucesso"))
            extrato["url"] = self.page.url
            return extrato
        except Exception as e:
            logger.error(f"Erro ao gerar extrato do processo: {e}")
            return {"sucesso": False, "erro": str(e)}

    def abrir_e_extrair_processo(
        self,
        numero_processo: str,
        headless: bool = False,
        max_andamentos: int = 0,
        expandir_partes: bool = True,
        salvar_html: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Fluxo completo de ponta a ponta: pesquisa o número, abre a tela de
        detalhe do processo e devolve o extrato pronto para a IA, junto com os
        resultados brutos da busca que originou a abertura.
        """
        self.ensure_page_open(headless=headless)
        resultados = self.buscar_processo(numero_busca=numero_processo, headless=headless)

        if not resultados:
            return {
                "sucesso": False,
                "etapa": "busca",
                "erro": f"A busca por '{numero_processo}' não retornou nenhum processo na tabela.",
                "total_encontrados": 0,
                "resultados_busca": [],
            }

        aberto = self.abrir_detalhes_processo(numero_processo=numero_processo)
        if not aberto:
            return {
                "sucesso": False,
                "etapa": "abertura",
                "erro": f"Não foi possível confirmar a abertura da tela do processo '{numero_processo}'.",
                "total_encontrados": len(resultados),
                "resultados_busca": resultados,
                "url": self.page.url if self.page and not self.page.is_closed() else None,
            }

        extrato = self.extrair_extrato_processo(
            max_andamentos=max_andamentos,
            expandir_partes=expandir_partes,
            salvar_html=salvar_html,
        )
        extrato["etapa"] = "extracao"
        extrato["total_encontrados"] = len(resultados)
        extrato["resultados_busca"] = resultados
        return extrato

    def close(self):
        """Fecha o navegador apenas se solicitado explicitamente."""
        if self.browser:
            logger.info("Encerrando navegador...")
            self.browser.close()
            self.browser = None
        if self.playwright:
            self.playwright.stop()
            self.playwright = None
        self.page = None
        self.context = None
        self.is_initialized = False
