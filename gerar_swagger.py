"""
Gera os arquivos de especificação OpenAPI a partir do app FastAPI.

Mantido como script porque 'swagger.yaml' é versionado no repositório para
importação em Postman/Insomnia/Swagger Editor — e uma cópia escrita à mão
inevitavelmente diverge do código. Rode depois de mexer em endpoints:

    python gerar_swagger.py
"""

import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    from api import app

    schema = app.openapi()

    caminho_json = os.path.join(BASE_DIR, "swagger.json")
    with open(caminho_json, "w", encoding="utf-8") as f:
        json.dump(schema, f, ensure_ascii=False, indent=2)
    print(f"OpenAPI JSON: {caminho_json}")

    try:
        import yaml
    except ImportError:
        print(
            "swagger.yaml NÃO foi atualizado: PyYAML não está instalado.\n"
            "Instale com: pip install pyyaml  (já consta em requirements.txt)",
            file=sys.stderr,
        )
        return 1

    caminho_yaml = os.path.join(BASE_DIR, "swagger.yaml")
    with open(caminho_yaml, "w", encoding="utf-8") as f:
        yaml.safe_dump(schema, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
    print(f"OpenAPI YAML: {caminho_yaml}")

    caminhos = len(schema.get("paths", {}))
    esquemas = len(schema.get("components", {}).get("schemas", {}))
    print(f"{caminhos} rota(s) e {esquemas} schema(s) exportados.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
