import sys
import os
import json
import logging
import argparse
from typing import Optional, Dict, Any, List
from dotenv import load_dotenv

from bot import JuridiqBot
from auth import login_bot, get_env_credentials
from scraper import fetch_protected_page, parse_page_summary

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("JuridiqMain")


def test_login(headless: bool = False, force_refresh: bool = False) -> Dict[str, Any]:
    """
    Função dedicada para testar especificamente o fluxo de autenticação e login na janela visível.
    """
    logger.info("==================================================")
    logger.info("       INICIANDO TESTE DA FUNÇÃO DE LOGIN         ")
    logger.info("==================================================")
    
    auth_result = login_bot(headless=headless, force_refresh=force_refresh)

    print("\n" + "=" * 50)
    print("           RELATÓRIO DO TESTE DE LOGIN            ")
    print("=" * 50)
    
    if auth_result["success"]:
        print(f" MÉTODO USADO:         [OK] {auth_result.get('method', 'Desconhecido')}")
        print(f" SESSÃO REAPROVEITADA: {'[SIM] (Sem passar pelo login)' if auth_result.get('reused_session') else '[NÃO] (Novo login efetuado)'}")
        print(" STATUS:               [OK] SUCESSO")
        print(f" URL FINAL ALCANÇADA:  {auth_result['final_url']}")
        print(f" ARQUIVO DE SESSÃO:    {auth_result.get('session_file', 'session_state.json')}")
        print(f" TOTAL COOKIES:        {len(auth_result['cookies'])}")
        
        key_cookies = [c['name'] for c in auth_result['cookies'] if 'token' in c['name'].lower() or 'user' in c['name'].lower() or 'id' in c['name'].lower()]
        print(f" COOKIES DE CHAVE:     {', '.join(key_cookies) if key_cookies else 'Nenhum especifico'}")
        print(" SESSAO HTTP:          Criada e pronta para requisicoes com 'requests'")
    else:
        print(f" MÉTODO USADO:         {auth_result.get('method', 'Desconhecido')}")
        print(" STATUS:               [FALHA] ERRO")
        print(f" ERRO DETECTADO:       {auth_result.get('error')}")
    
    print("=" * 50 + "\n")
    return auth_result


def buscar_processo_persistente(numero_busca: str, headless: bool = False, force_refresh: bool = False) -> List[Dict[str, str]]:
    """
    Realiza a busca pelo termo (Nome, CPF/CNPJ, Processo) mantendo a janela do NAVEGADOR VISÍVEL NA TELA.
    """
    bot = JuridiqBot.get_instance()
    resultados = bot.buscar_processo(numero_busca, headless=headless)

    print("\n" + "=" * 50)
    print(f"     RESULTADOS DA BUSCA POR: '{numero_busca}'     ")
    print("=" * 50)
    if resultados:
        for idx, proc in enumerate(resultados, 1):
            print(f"[{idx}] Número/Identificação: {proc.get('status') or proc.get('numero_processo')}")
            print(f"    Partes / Envolvidos:    {proc.get('partes') or proc.get('ultima_movimentacao')}")
            print(f"    Resumo das Colunas:     {proc.get('resumo')}")
            print("-" * 50)
    else:
        print(" Nenhum processo encontrado para o termo especificado.")
    print("=" * 50 + "\n")
    print(" [INFO] O navegador permanece VISÍVEL NA TELA e pronto para as próximas buscas.\n")

    return resultados


def run_full_bot(headless: bool = False, force_refresh: bool = False):
    """
    Função principal que orquestra o fluxo do Bot na janela visível do navegador.
    """
    logger.info("Iniciando fluxo completo do Bot Juridiq com navegador visível na tela...")
    bot = JuridiqBot.get_instance()
    page = bot.ensure_page_open(headless=headless, force_refresh=force_refresh)

    print("\n" + "=" * 50)
    print("   NAVEGADOR VISÍVEL INICIALIZADO E MANTIDO ABERTO   ")
    print("=" * 50)
    print(f" URL ATIVA NA ABA: {page.url}")
    print(" STATUS DA SESSÃO: Autenticado na HOME_PAGE (/law-suits)")
    print(" O navegador continuará VISÍVEL NA TELA aguardando chamadas de busca.")
    print("=" * 50 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Juridiq Bot - Automação Visível, API e Scraping")
    parser.add_argument("--server", action="store_true", help="Inicia o servidor de API REST HTTP (FastAPI) na porta 8000")
    parser.add_argument("--port", type=int, default=8000, help="Porta para o servidor de API (Padrão: 8000)")
    parser.add_argument("--test-login", action="store_true", help="Executa a verificação e teste da função de login na janela visível")
    parser.add_argument("--search", type=str, help="Executa a busca por Nome, CPF ou Processo na janela visível")
    parser.add_argument("--force-login", action="store_true", help="Força a execução de um novo login descartando a sessão salva")
    parser.add_argument("--headless", action="store_true", help="Ocultar janela do navegador (Headless=True)")
    
    args = parser.parse_args()
    headless_mode = args.headless  # Padrão é False (navegador visível)

    if args.server:
        from api import start_server
        start_server(port=args.port)
    elif args.search:
        buscar_processo_persistente(args.search, headless=headless_mode, force_refresh=args.force_login)
    elif args.test_login:
        test_login(headless=headless_mode, force_refresh=args.force_login)
    else:
        run_full_bot(headless=headless_mode, force_refresh=args.force_login)


if __name__ == "__main__":
    main()
