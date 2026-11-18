# QG — Quartel General

App web pessoal da Ana, dentro de `https://app.portellolabs.co/qg`.

Um lugar só para o dia: clima + o que vestir, agenda com hora de sair, ciclo,
tarefas, trânsitos e a caixa (e-mails + WhatsApp).

## Como roda

```
Cloudflare Tunnel (nas-ingest)          este container
app.portellolabs.co/qg  ──^/qg──▶  127.0.0.1:8792  (server.py, stdlib puro)
                                        │
                                        ├─ collector.py  → monta data/snapshot.json
                                        │    clima/rotas  /opt/data/daily/sources.py
                                        │    agenda       Google Calendar REST
                                        │    ciclo        /opt/data/health/scripts/cycle.py
                                        │    astro/lua    /opt/data/health/scripts/astro.py
                                        │    todo         /opt/data/tasks/ana-todo.md
                                        │    e-mails      himalaya --json (3 contas)
                                        │    whatsapp     /opt/data/whatsapp-inbox/messages.jsonl
                                        └─ web/  (index.html, app.js, style.css)
```

O app **não duplica** lógica: o ciclo, o astro, o clima e as rotas são os mesmos
scripts do relatório diário. Se um deles mudar, o QG acompanha.

O snapshot é recompilado:

- pelo cron `QG — snapshot de dados` a cada 30 min (`/opt/data/scripts/qg_refresh.py`);
- pelo próprio servidor quando o snapshot passa de 15 min (`snapshot_ttl_minutes`);
- no botão ↻ e logo depois do login.

## Acesso

- Login com Google (OAuth authorization code, server-side) e allowlist
  `allowed_emails` do `qg.config.json` — hoje só `analpbastos@gmail.com`.
- O mesmo consentimento pede `calendar.readonly`, então o token que o QG guarda
  em `/opt/data/secrets/qg-google-token.json` alimenta a aba Agenda **e** o
  relatório diário do Hermes (o QG espelha o token em `/opt/data/google_token.json`;
  o espelho carrega só o escopo de calendário — os outros escopos do token antigo
  estão mortos desde out/2026 e precisam de um consentimento novo pelo Hermes).
- Sessão: cookie `qg_sid` assinado com HMAC-SHA256 (segredo em
  `/opt/data/secrets/qg-session-secret`), HttpOnly, Secure, SameSite=Lax, 30 dias.
- Plano B: chave de acesso em `/opt/data/secrets/qg-access-token`
  (formulário em `/qg/login`, rate-limit de 8 tentativas/10 min por IP).

### Configurar o login do Google (uma vez)

O cliente OAuth atual do Hermes é do tipo *installed* (desktop), que não serve
para um app web. No Google Cloud Console, projeto do cliente `613334452704-…`:

1. **APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth →
   Aplicativo da Web.**
   - Origens JavaScript autorizadas: `https://app.portellolabs.co`
   - URIs de redirecionamento autorizados: `https://app.portellolabs.co/qg/auth/callback`
2. Salve o **Client ID** em `google_client_id` no `qg.config.json` e o **Client
   Secret** em `/opt/data/secrets/qg-google-client-secret` (uma linha, 0600).
3. **Tela de consentimento → Publicar aplicativo** (sair de *Testing*). Em
   *Testing* o refresh token expira em 7 dias — foi o que derrubou a agenda em
   outubro.
4. Abra `https://app.portellolabs.co/qg/login` → **Entrar com Google** → autorize.

O primeiro login já grava o refresh token do Calendar.

## Operação

| o quê | onde |
|---|---|
| servidor | `server.py` na 8792, log em `/opt/data/cache/qg-server.log` |
| watchdog | cron `QG — watchdog` (5 min) → `/opt/data/scripts/qg_watchdog.sh` |
| snapshot | cron `QG — snapshot` (30 min) → `/opt/data/scripts/qg_refresh.py` |
| túnel | regra `^/qg` em `/opt/data/home/.cloudflared/config.yml` |
| dados | `/opt/data/workspace/qg/data/snapshot.json` |

Testes rápidos:

```bash
curl -s http://127.0.0.1:8792/qg/api/health
/opt/data/health/.venv/bin/python /opt/data/workspace/qg/collector.py   # build manual
```

Logar sem Google (local): `curl -X POST localhost:8792/qg/auth/token -d '{"key":"..."}'`
— o cookie é `Secure`, então fora do Chrome/localhost use o navegador.

## Abas

- **Hoje** — saudação, clima (agora, máx/mín, janela de chuva, UV), sugestão de
  roupa/levar, próximas horas, próximo compromisso com hora de sair, agenda do
  dia, ciclo, lua, tarefas e resumo da caixa.
- **Agenda** — 14 dias do Google Calendar com rota, fases da lua por dia e
  camada do ciclo (menstruação prevista, janela fértil, ovulação, TPM).
- **Ciclo** — dia, fase, anel do ciclo, previsões, histórico, padrões de sintoma
  e a leitura completa (mesmo texto do relatório diário).
- **Tarefas** — o `ana-todo.md` com marcar/desmarcar (mesmo arquivo do Hermes).
- **Trânsitos** — lua, eclipses, trânsitos do dia, estações e aspectos de fundo.
- **Caixa** — e-mails das 3 contas (24 h) e WhatsApp (no vácuo + conversas).
