import os
import logging
from typing import Optional, Dict, Any, List, Union
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, Playwright, Browser, BrowserContext, Page

from auth import get_env_credentials, is_session_valid
from scraper import search_lawsuit_playwright, parse_lawsuits_table, apply_combined_filters

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("JuridiqBot")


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

    def ensure_page_open(self, headless: bool = False, force_refresh: bool = False) -> Page:
        """
        Garante que o navegador visível (headless=False por padrão) e a página principal (/law-suits) estejam abertos.
        Se a aba já estiver aberta e ativa, reaproveita a janela aberta sem fechar o site.
        """
        email, password, login_url, home_url, env_headless, session_file = get_env_credentials()
        use_headless = headless if headless is not None else env_headless

        # PASSO 1: Verificar se a página já está aberta e respondendo na home
        if self.page and not self.page.is_closed():
            try:
                current_url = self.page.url
                if "sign-in" not in current_url and "login" not in current_url:
                    logger.info("Aba do navegador visível já está aberta na página principal! Reaproveitando janela existente.")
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
            self.page = self.context.new_page()
            
            if is_session_valid(self.page, home_url):
                logger.info("Sessão válida! O navegador está aberto e visível na página de processos.")
                self.is_initialized = True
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
        self.page = self.context.new_page()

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

        if "law-suits" not in page.url:
            logger.info(f"Navegando para o painel de processos na aba aberta ({home_url})...")
            page.goto(home_url, wait_until="domcontentloaded")
            page.wait_for_timeout(2000)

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
