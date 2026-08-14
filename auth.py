import os
import logging
from typing import Optional, Tuple, Dict, Any
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("JuridiqAuth")


def get_env_credentials() -> Tuple[str, str, str, str, bool, str]:
    """Carrega e retorna credenciais, URLs e caminho do arquivo de sessão configurados no .env."""
    load_dotenv()
    email = os.getenv("JURIDIQ_EMAIL") or os.getenv("EMAIL") or ""
    password = os.getenv("JURIDIQ_PASSWORD") or os.getenv("PASSWORD") or ""
    login_url = os.getenv("LOGIN_PAGE", "https://dashboard.juridiq.com.br/sign-in")
    home_url = os.getenv("HOME_PAGE", "https://dashboard.juridiq.com.br/law-suits")
    headless_val = os.getenv("HEADLESS", "true").lower() in ("true", "1", "yes")
    session_file = os.getenv("SESSION_FILE", "session_state.json")

    if not email or not password:
        logger.warning("Credenciais de e-mail ou senha não foram especificadas adequadamente no .env!")

    return email, password, login_url, home_url, headless_val, session_file


def create_authenticated_session(cookies: list, user_agent: str) -> requests.Session:
    """Converte cookies extraídos do Playwright em um objeto requests.Session()."""
    session = requests.Session()
    session.headers.update({
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    })
    
    for c in cookies:
        session.cookies.set(
            name=c["name"],
            value=c["value"],
            domain=c.get("domain", ""),
            path=c.get("path", "/")
        )
        if c["name"] == "user-token":
            session.headers.update({"Authorization": f"Bearer {c['value']}"})

    return session


def is_session_valid(page, home_url: str, timeout: int = 15000) -> bool:
    """
    Verifica se a sessão atual salva é válida navegando diretamente para a página protegida.
    Retorna True se permanecer autenticado e False se for redirecionado para a página de sign-in.
    """
    try:
        logger.info(f"Verificando validade da sessão existente na rota protegida: {home_url}...")
        page.goto(home_url, wait_until="domcontentloaded", timeout=timeout)
        page.wait_for_timeout(2000)
        
        current_url = page.url
        logger.info(f"URL acessada na verificação de sessão: {current_url}")

        # Se for redirecionado para a página de login/sign-in, a sessão é inválida
        if "sign-in" in current_url or "login" in current_url:
            logger.info("Sessão salva expirou ou é inválida (redirecionado para sign-in).")
            return False

        # Verificar se existe algum formulário de login visível
        if page.is_visible("input[type='password']") or page.is_visible("input[name='email']"):
            logger.info("Formulário de login detectado na página. Sessão inválida.")
            return False

        logger.info("Sessão válida confirmada! Autenticação mantida com sucesso.")
        return True
    except Exception as e:
        logger.warning(f"Erro ao validar sessão na página inicial: {e}")
        return False


def login_via_playwright(
    headless: bool = True,
    force_refresh: bool = False,
    timeout: int = 30000
) -> Dict[str, Any]:
    """
    Realiza o fluxo de autenticação e navegação utilizando o Playwright.
    1. Verifica se existe um session_state.json em disco.
    2. Se existir e force_refresh=False, valida a sessão navegando diretamente para a área protegida.
    3. Se for válida, reaproveita os tokens/cookies sem refazer a rotina de login.
    4. Se for inválida ou inexistente, executa o login completo e salva o novo estado em disco.
    """
    email, password, login_url, home_url, _, session_file = get_env_credentials()
    logger.info(f"Iniciando gerenciador de autenticação (Headless: {headless}, Forçar Novo Login: {force_refresh})...")

    result: Dict[str, Any] = {
        "success": False,
        "method": "Navegador Playwright",
        "reused_session": False,
        "session": None,
        "cookies": [],
        "user_agent": "",
        "final_url": "",
        "session_file": session_file,
        "error": None
    }

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=headless)
            
            # PASSO 1: Verificar se existe arquivo de sessão em disco e se podemos reaproveitá-lo
            if os.path.exists(session_file) and not force_refresh:
                logger.info(f"Arquivo de sessão encontrado em disco: {session_file}. Testando reaproveitamento de tokens...")
                context = browser.new_context(
                    storage_state=session_file,
                    viewport={"width": 1280, "height": 800},
                    locale="pt-BR"
                )
                page = context.new_page()
                user_agent = page.evaluate("navigator.userAgent")

                if is_session_valid(page, home_url, timeout=timeout):
                    cookies = context.cookies()
                    final_url = page.url
                    browser.close()

                    session = create_authenticated_session(cookies, user_agent)
                    result["success"] = True
                    result["reused_session"] = True
                    result["method"] = "Navegador Playwright (Sessão Reutilizada do Disco)"
                    result["session"] = session
                    result["cookies"] = cookies
                    result["user_agent"] = user_agent
                    result["final_url"] = final_url
                    logger.info("SESSAO REAPROVEITADA COM SUCESSO! Login evitado.")
                    return result
                else:
                    logger.info("Sessão salva em disco expirou. Iniciando processo de novo login...")
                    context.close()

            # PASSO 2: Novo Login se a sessão não existir, for inválida ou se forçado pelo usuário
            logger.info("Executando rotina de login no formulário...")
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                locale="pt-BR"
            )
            page = context.new_page()
            user_agent = page.evaluate("navigator.userAgent")

            logger.info(f"Navegando para {login_url}...")
            page.goto(login_url, wait_until="domcontentloaded", timeout=timeout)

            # Localizar seletor de e-mail
            email_selectors = [
                "input[name='email']",
                "input[type='email']",
                "input[id='email']",
                "input[placeholder*='e-mail' i]",
                "input[placeholder*='email' i]",
                "input[type='text']"
            ]
            email_field = None
            for sel in email_selectors:
                if page.is_visible(sel):
                    email_field = sel
                    break
            
            if not email_field:
                raise Exception("Campo de e-mail não encontrado na página de login.")

            page.fill(email_field, email)

            # Localizar seletor de senha
            pass_selectors = [
                "input[name='password']",
                "input[type='password']",
                "input[id='password']",
                "input[placeholder*='senha' i]"
            ]
            pass_field = None
            for sel in pass_selectors:
                if page.is_visible(sel):
                    pass_field = sel
                    break

            if not pass_field:
                raise Exception("Campo de senha não encontrado na página de login.")

            page.fill(pass_field, password)

            # Clicar em Entrar / Submit
            submit_selectors = [
                "button[type='submit']",
                "button:has-text('Entrar')",
                "button:has-text('Sign in')",
                "button:has-text('Acessar')",
                "input[type='submit']"
            ]
            submit_btn = None
            for sel in submit_selectors:
                if page.is_visible(sel):
                    submit_btn = sel
                    break

            if submit_btn:
                logger.info(f"Clicando no botão de submit ({submit_btn})...")
                page.click(submit_btn)
            else:
                logger.info("Botão de submit não encontrado, enviando com Enter...")
                page.press(pass_field, "Enter")

            page.wait_for_timeout(4000)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass

            final_url = page.url

            # PASSO 3: Salvar o estado da sessão (cookies, localStorage, sessionStorage) em disco
            logger.info(f"Salvando o estado da nova sessão em disco: {session_file}...")
            context.storage_state(path=session_file)

            cookies = context.cookies()
            browser.close()

            session = create_authenticated_session(cookies, user_agent)

            result["success"] = True
            result["reused_session"] = False
            result["method"] = "Navegador Playwright (Novo Login Realizado)"
            result["session"] = session
            result["cookies"] = cookies
            result["user_agent"] = user_agent
            result["final_url"] = final_url
            logger.info("Novo login concluído e estado salvo com sucesso!")

        except Exception as e:
            logger.error(f"Falha no fluxo de autenticação via Playwright: {e}")
            result["error"] = str(e)

    return result


def login_bot(
    headless: Optional[bool] = None,
    force_refresh: bool = False,
    timeout: int = 30000
) -> Dict[str, Any]:
    """
    Função principal de login com persistência.
    Tenta primeiramente validar e reutilizar a sessão salva em disco (session_state.json).
    Se for inválida ou inexistente (ou se force_refresh=True), efetua novo login e salva o estado.
    """
    _, _, _, _, env_headless, _ = get_env_credentials()
    use_headless = headless if headless is not None else env_headless

    return login_via_playwright(headless=use_headless, force_refresh=force_refresh, timeout=timeout)


if __name__ == "__main__":
    auth_result = login_bot()
    print("Método Utilizado:", auth_result.get("method"))
    print("Sessão Reutilizada?:", "SIM" if auth_result.get("reused_session") else "NÃO")
    print("Resultado Autenticação:", "SUCESSO" if auth_result["success"] else f"FALHA: {auth_result['error']}")
