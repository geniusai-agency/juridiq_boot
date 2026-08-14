# Relatório Técnico: Análise da API REST vs Login via Navegador (Playwright)

## 📌 Contexto
Durante os testes de engenharia reversa do Juridiq, identificamos o endpoint direto de autenticação via API REST utilizado pelo frontend em React.

---

## 🔍 Detalhes do Endpoint REST Descoberto

- **URL**: `POST https://www.api.juridiq.com.br/auth/login`
- **Headers Necessários**:
  ```http
  Accept: application/json, text/plain, */*
  Content-Type: application/json
  Origin: https://dashboard.juridiq.com.br
  Referer: https://dashboard.juridiq.com.br/
  User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 ...
  ```
- **Payload Raw**:
  ```json
  {
    "email": "contato@lelisadvocacia.com.br",
    "password": "********"
  }
  ```
- **Comando cURL de Referência**:
  ```bash
  curl --url 'https://www.api.juridiq.com.br/auth/login' \
    -H 'Accept: application/json, text/plain, */*' \
    -H 'Content-Type: application/json' \
    -H 'Origin: https://dashboard.juridiq.com.br' \
    -H 'Referer: https://dashboard.juridiq.com.br/' \
    --data-raw '{"email":"contato@lelisadvocacia.com.br","password":"..."}'
  ```

---

## ⚠️ Motivo do Arquivamento e Decisão Técnica

1. **Rate Limiting Estrito (HTTP 429)**:
   - A API da Juridiq aplica restrição severa de taxa de requisições no endpoint `/auth/login` (`x-ratelimit-limit: 10` requisições por minuto por IP).
   - Em execuções frequentes ou em lote de bots, o limite é rapidamente atingido, gerando bloqueio `429 Too Many Requests`.

2. **Gerenciamento Completo de Estado e Cookies do Navegador**:
   - O login automatizado via navegador (**Playwright**) simula a navegação real de um usuário, estabelecendo todos os cookies de sessão de terceiros, contextos do DOM e tokens de telemetria necessários para o funcionamento contínuo das telas internas.

3. **Decisão**:
   - A abordagem de login via API REST foi devidamente comentada e arquivada no código ([auth.py](file:///c:/Users/geniu/OneDrive/Documentos/juridiq_boot/auth.py)).
   - O bot utiliza por padrão o **Playwright com navegador**, garantindo estabilidade e resiliência contra rate limits da API REST de autenticação.
