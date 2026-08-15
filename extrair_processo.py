"""
CLI de extração do processo aberto no Juridiq.

Gera, a partir do HTML da tela de detalhe do processo, o extrato em duas formas:
  - <saida>.json -> dados estruturados
  - <saida>.md   -> texto Markdown pronto para o prompt de uma IA

Uso:
    python extrair_processo.py pages/processo_open.html
    python extrair_processo.py pages/processo_open.html -o relatorios/meu_extrato
    python extrair_processo.py pages/processo_open.html --max-andamentos 20 --print
"""

import argparse
import json
import os
import sys

from scraper import parse_lawsuit_detail, build_lawsuit_ai_extract


def main() -> int:
    parser = argparse.ArgumentParser(description="Gera o extrato de dados de um processo do Juridiq.")
    parser.add_argument("html", help="Caminho do HTML da tela de processo aberto")
    parser.add_argument("-o", "--saida", default=None, help="Prefixo dos arquivos de saída (sem extensão)")
    parser.add_argument("--max-andamentos", type=int, default=0, help="Limite de andamentos no Markdown (0 = todos)")
    parser.add_argument("--print", dest="imprimir", action="store_true", help="Imprime o Markdown no terminal")
    args = parser.parse_args()

    if not os.path.exists(args.html):
        print(f"Arquivo não encontrado: {args.html}", file=sys.stderr)
        return 1

    with open(args.html, "r", encoding="utf-8") as f:
        html = f.read()

    dados = parse_lawsuit_detail(html)
    texto = build_lawsuit_ai_extract(dados, max_andamentos=args.max_andamentos)

    if not dados.get("sucesso"):
        print(f"Falha ao extrair: {dados.get('erro')}", file=sys.stderr)
        return 2

    numero = (dados.get("processo") or {}).get("numero_cnj") or "processo"
    prefixo = args.saida or os.path.join("relatorios", f"extrato_{numero.replace('.', '_').replace('-', '_')}")
    os.makedirs(os.path.dirname(prefixo) or ".", exist_ok=True)

    with open(f"{prefixo}.json", "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
    with open(f"{prefixo}.md", "w", encoding="utf-8") as f:
        f.write(texto + "\n")

    total = (dados.get("andamentos") or {}).get("total", 0)
    print(f"Processo {numero} | {total} andamento(s)")
    print(f"JSON: {prefixo}.json")
    print(f"Markdown (IA): {prefixo}.md")

    if args.imprimir:
        print()
        print(texto)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
