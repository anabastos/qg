# QG — Quartel General

App web pessoal da Ana, dentro de `https://app.portellolabs.co/qg`.

Quatorze abas num lugar só: o dia (clima, roupa, agenda com hora de sair, ciclo,
trânsitos), tarefas, a caixa (e-mails + WhatsApp) e o **Zap** (as conversas inteiras
do WhatsApp, para ler) — mais a parte de trabalho:
**eventos** (agenda + mídia + post no site), a parte de DJ em **três abas** (mídia kit,
como **Música** — SoundCloud, mídia kit, eventos e tabs/sheets), **roteiros** escritos
por conversa e o **guarda-roupa** (o Whering dela, com apagar/adicionar peça depois do
login Google).

## Telas

Interface escura, verde neon como acento, feita pra ler no celular e no desktop.
As capturas são do app rodando com dados reais (`docs/screenshots/`).

### Hoje — o dia em uma tela
Clima com janela de chuva e UV, o que vestir/levar e, logo abaixo, **a fase do ciclo à
esquerda e o próximo compromisso à direita** (com hora de sair). Na linha seguinte, os
**compromissos do dia à esquerda e as tarefas à direita**; no celular o próximo
compromisso sobe para o topo. Fecha com o resumo da Inbox.

![Aba Hoje](docs/screenshots/hoje.webp)

### Agenda — 14 dias, semana ou mês
Google Calendar com rota até o compromisso. Três visões: **14 dias**, **semana** e
**mês** — as três com fase da lua e a camada do ciclo em cada dia (menstruação
prevista, janela fértil, ovulação, TPM). No mês cada célula mostra a lua, a barra do
ciclo e os eventos com horário; ↑↓ navega entre meses/semanas e "hoje" volta.

![Agenda — visão de mês](docs/screenshots/agenda.webp)

Visão de semana, com a agenda de cada dia aberta:

![Agenda — visão de semana](docs/screenshots/agenda-semana.webp)

### Ciclo — hormônios, corrimento e o que você sente
Dia, fase e anel do ciclo; previsões, histórico e, no lugar do texto corrido:
um **gráfico das quatro curvas hormonais** (progesterona, estrogênio, testosterona,
LH·FSH) com marcador no dia de hoje e a leitura da subfase; uma caixa de **corrimento
esperado** com cinco ilustrações (seco, grudento, cremoso, clara de ovo, sangue) e as
da fase destacadas; e **só os sintomas que você registrou na fase atual**.

![Aba Ciclo](docs/screenshots/ciclo.webp)

### Tarefas
A lista lê e grava no **Notion** (página *Kanban life* → database **TO DO**), a mesma
fonte que o Hermes usa. A grade é agrupada **pela data do `Fim`** (a ordem é data
crescente, depois nome); `Bloqueada` marcado = **Blocked**. Marcar aqui salva no NAS
(`/opt/data/tasks/checked/done-<data>.txt` + `completed.jsonl`) e **manda a página pra
lixeira do Notion** — o board fica só com o que está aberto.

- **Cinco visões** no topo (segmented): **dia** (padrão — um dia só, tarefa em card
  grande com as **tags** do Notion e o **até quando**: `⏳ hoje`, `até 12/12`,
  `📆 9/12 → 14/12`, `⏰ atrasada · 8/08`, mais o projeto e a hora; as atrasadas abrem
  num bloco no topo do dia de hoje), **3 dias**, **semana**, **14 dias** e **mês**.
  `‹ ›` anda de dia (dia/3 dias) ou de semana/quinzena/mês; `hoje` volta pro zero.
- **Um dia ou um intervalo**: tarefa com `Início` ≠ `Fim` aparece em **todos os dias**
  do intervalo na grade (barra neon, `▸` no começo, esmaecida no meio, `✓`/detalhes no
  fim); no mês, chip nas duas pontas e pontinhos no meio. Sem `Início`, a tarefa é de
  **data única** e vive só no dia do `Fim` (o Notion fica com uma data só).
- **+** cria tarefa na data source. O dia escolhido vira o `Fim`; marcando
  **📆 tem data de fim diferente** aparece um segundo campo e a tarefa nasce como
  intervalo (`Início` → `Fim`). Pedir "esta semana" salva **sem data** (rotina).
- **🧩 tarefa pai** no formulário do **+** (e o campo **Pai** no painel do card): a
  tarefa nasce como **sub-item** do projeto escolhido (`Parent item` no Notion). A
  lista vem em dois grupos — **projetos** (páginas que já têm sub-tarefas) e **páginas
  soltas** — e o `+` lembra o último pai escolhido, pra cadastrar várias tarefas do
  mesmo projeto em sequência. Trocar o pai no painel do card move a tarefa de projeto.
- **Arrastar** troca o `Fim` (soltar num horário grava data + hora).
- **Faixa "rotina · sem data (pai on going)"**: só tarefa **sem data nenhuma** cujo
  projeto pai está `On going` — retrato do que não tem dia marcado. `Bloqueada` vai
  pra faixa **Blocked**.
- O painel da tarefa alterna entre **data única** (esconde `Início`, grava só `Fim`) e
  **intervalo (início → fim)**; salvar e marcar feita mostram o estado na hora
  (`salvando…` / `marcando…`) e a confirmação de "marcar feita" abre **acima** do painel.
- **🔒 bloquear** pede o motivo, marca `Bloqueada` e grava o motivo no campo `Text`
  (mostrado como `Tarefa → motivo`); **🔓** desmarca e devolve pra faixa de origem.
- Sem token (`/opt/data/secrets/notion-token`), a aba cai no `ana-todo.md` antigo, só
  leitura, com um aviso no topo.

![Aba Tarefas — visão de 1 dia](docs/screenshots/tarefas.webp)

![Aba Tarefas — visão de 3 dias](docs/screenshots/tarefas-3dias.webp)

### Trânsitos — o céu agora, planeta por planeta
Cada planeta tem um desenho próprio (com anel, faixas e manchas), a posição de
agora, o que ele significa e o que está pedindo no signo em que está. Tocar em
"o que X faz em cada signo" abre os 12 signos com a leitura de cada um; ℞ marca
retrógrado. Abaixo: lua, eclipses, trânsitos do dia, estações e aspectos de fundo.

![Aba Trânsitos](docs/screenshots/transitos.webp)

### Eventos — do rolê ao post no site
Título, data, hora, duração e local viram evento no Google Calendar; mídia vai pro
NAS; o post é publicado em `anabastos.me/dj` por pull request, e o caderno guarda o
brainstorm com referências (Tidal, Spotify, YouTube, SoundCloud).

![Aba Eventos](docs/screenshots/eventos.webp)

### Mídia kit — o que o site mostra
Logos, fotos, vídeos de festa e presskit numa pasta do NAS. Cada arquivo tem um
**check "aparece no site"** (marcado por padrão) — desmarcar tira do site sem apagar
nada, e tem "marcar/desmarcar todas" por categoria.

![Aba Mídia kit](docs/screenshots/midia.webp)

### SoundCloud — conta, mixes e números
Conta conectada, contadores atuais (seguidores, faixas, curtidas, reposts) e o envio
de mix direto pro SoundCloud, sem sair do QG. Era um painel dentro da aba do mídia
kit; virou aba própria porque são coisas diferentes: aqui mexe **na conta**, lá no
mídia kit mexe **no que o site exibe**.

![Aba SoundCloud](docs/screenshots/soundcloud.webp)

### Música — SoundCloud, mídia kit e eventos
Tudo que é música mora numa aba só. Dentro de **Música**:

- **DJ** (sub-aba) → **SoundCloud** (conta, números e envio de mix), **Mídia kit**
  (o que o site exibe) e **Eventos** (cadastro do rolê + publicação no
  `anabastos.me/dj` por PR).
- **Tabs** — biblioteca de tabs/sheets.

A antiga aba **Posts DJ** saiu: o Eventos já cobre cadastrar e publicar o post no
Feed, então não fazia sentido manter dois caminhos pro mesmo `eventos.json`.
Links antigos (`?tab=eventos|midia|soundcloud|tabs`) continuam abrindo a sub-aba
certa.

![Aba SoundCloud](docs/screenshots/soundcloud.webp)

### Guarda-roupa — o Whering aqui dentro
As 165 peças do Whering da Ana (`anapbastos`) com miniatura, busca, filtro por
categoria/cor, favoritas e "nunca usadas". A lista vem do sync local
(`/opt/data/wardrobe/anapbastos`, gerado pelo `whering_sync.py`); o botão
**↻ sincronizar** roda o sync de novo.

Para **adicionar** e **apagar** de verdade na conta é preciso entrar na Whering,
dentro da aba: a Whering
**não tem login com Google** (o app deles é e-mail + senha no Firebase), então o
formulário faz o `signInWithPassword` **direto do navegador** pro Firebase deles —
a senha nunca passa pelo servidor do QG. O navegador manda só o `refreshToken`,
que fica em `/opt/data/secrets/whering-token.json` (0600) depois de conferido: o
`uid` tem que ser o da Ana (`PCOvgx9CW3ffWdEYmBsXfMZzZpC2`), senão é recusado.

![Aba Guarda-roupa](docs/screenshots/guardaroupa.webp)

### Tabs — violão, teclado, ukulele
Link ou PDF, com tags de instrumento, dificuldade e as suas. Filtro: OU dentro da
categoria, E entre categorias.

![Aba Tabs](docs/screenshots/tabs.webp)

### Roteiros — content writer por conversa
Projeto + chat: você joga informação solta e o roteiro em markdown é reescrito
inteiro a cada mensagem (DeepSeek), com copiar/baixar `.md`.

![Aba Roteiros](docs/screenshots/roteiros.webp)

### Inbox — e-mails e WhatsApp
As 3 contas de e-mail das últimas 24 h e o WhatsApp (no vácuo + conversas esperando
resposta). O e-mail abre no painel da direita.

- **Busca**: campo `buscar em todos os e-mails (palavra-chave)…` procura no INBOX inteiro
  (assunto, corpo e remetente; `GET /api/email/search?q=&account=`) e mostra os resultados
  com data — respeita o filtro de conta ligado.
- **Excluir**: checkbox em cada linha + barra `todos` / `excluir N` (`POST /api/email/delete_batch`).
  A linha some da lista na hora (otimista) e volta se o servidor recusar.
- **Teclado**: com um e-mail aberto, `Backspace`/`Delete` abre a confirmação (botão “excluir”
  já focado) → `Enter` confirma, `Esc` cancela.
- **Link**: abre em nova aba (`allow-popups` no sandbox + `target="_blank"` nos `<a>` e
  `<base target="_blank">`). Em texto puro a URL também vira link clicável.

![Aba Caixa](docs/screenshots/caixa.webp)

### Zap — as conversas do WhatsApp
Lista de conversas (30 dias por padrão, com 7/90/tudo), busca por nome ou dentro das
mensagens, filtros (esperando resposta, 1:1, grupos) e a conversa inteira em bolhas,
com separador de dia, nome de quem falou nos grupos, a formatação do WhatsApp
(`*negrito*`, `_itálico_`) e “↑ anteriores” para voltar no histórico.

![Aba Zap](docs/screenshots/zap.webp)

### No celular

| Hoje | Mídia kit | Eventos | Guarda-roupa | Zap |
|---|---|---|---|---|
| <img src="docs/screenshots/hoje-mobile.webp" width="170" alt="Hoje no celular"> | <img src="docs/screenshots/midia-mobile.webp" width="170" alt="Mídia kit no celular"> | <img src="docs/screenshots/eventos.webp" width="170" alt="Eventos no celular"> | <img src="docs/screenshots/guardaroupa-mobile.webp" width="170" alt="Guarda-roupa no celular"> | <img src="docs/screenshots/zap-mobile.webp" width="170" alt="Zap no celular"> |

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
                                        │    todo         Notion TO DO (Kanban life)
                                        │    e-mails      himalaya --json (3 contas)
                                        │    whatsapp     /opt/data/whatsapp-inbox/messages.jsonl
                                        ├─ zap.py       → índice incremental do log do WhatsApp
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

Atalho: com a sessão aberta, `https://app.portellolabs.co/qg/setup` tem um formulário
que grava o Client ID no `qg.config.json` e o secret em
`/opt/data/secrets/qg-google-client-secret` (0600) — sem passar credencial por chat.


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

## Tabs e sheets (aba `tabs`)

`sheets.py` · dados em `data/sheets/` (`index.json` + `pdfs/<id>.pdf`).

- Item = **link** ou **PDF** (até 60 MB; valida o magic `%PDF`). PDF é servido por
  `GET /api/sheets/pdf/<id>` (autenticado, `inline`).
- Tags em três categorias: `instrumento` (violão, teclado, ukulele), `dificuldade`
  (fácil, médio, difícil) e `outras` (livre). Tag nova digitada no formulário entra
  sozinha em `outras`; dá pra criar/apagar em `/api/sheets/tag[/delete]`.
- Filtro: **OU dentro da categoria, E entre categorias** (violão OU ukulele) E
  (fácil). É client-side — `shMatches()` em `web/app.js`. Tem busca por texto também.

## Roteiros (aba `roteiros`)

`writer.py` · dados em `data/writer/<id>/project.json` (mensagens + `script`).

- A conversa é a interface: cada mensagem vai pro modelo com o briefing, o roteiro
  atual e as últimas 12 mensagens; o modelo devolve **JSON** `{resposta, roteiro}`
  e o roteiro volta **inteiro reescrito** (não diff).
- Modelo: DeepSeek (`writer_model` no `qg.config.json`, default `deepseek-chat`),
  chave em `DEEPSEEK_API_KEY` (env ou `/opt/data/.env`).
- Roteiro editável à mão na aba (`editar` → textarea → salvar), com copiar e
  baixar `.md`. Apagar projeto manda pra `.trash-writer/` ao lado de `data/`.

## Mídia kit (aba `midia`)

`mediakit.py` · dados em `/opt/data/mediakit` (volume do NAS, fora do repo):

```
library.json   um item por arquivo: título, legenda, crédito, tags, ordem, site on/off
logo/ fotos/ videos/ bio/   originais
thumbs/        webp 1400px (PIL) e poster de vídeo (ffmpeg)
.trash/        removidos (recuperáveis)
```

- **Upload** pela aba (base64, 90 MB) ou jogando arquivo direto na pasta + "escanear
  pasta do NAS". Dedupe por **sha256**: o mesmo arquivo não entra duas vezes.
- **Publicado no site** é um flag por item (`site`, **padrão ligado**), editável
  pelo **check no card** ou em lote (`POST /api/mediakit/site` com `category` ou
  `value`). O manifesto público `/qg/mediakit/manifest.json` só lista o que está
  marcado; o app sempre vê tudo.
- Rotas públicas (sem sessão): `GET /mediakit/manifest.json`, `/mediakit/file/<id>`,
  `/mediakit/thumb/<id>` — é daqui que o anabastos.me/dj lê a seção Mídia.
- Miniaturas: PIL (instalado no venv de health) para imagem, ffmpeg/ffprobe para
  poster e duração de vídeo. "regenerar miniaturas" refaz tudo.
- Aba: totais, ações (escanear, miniaturas), upload por categoria, grid de cards,
  e editor por item (título/legenda/crédito/tags, publicar no site, ↑↓ ordem,
  abrir original, copiar link, remover → lixeira).

### SoundCloud (aba `soundcloud`)

O painel SoundCloud é uma aba própria, separada do mídia kit do site: conecta a conta,
envia mixes e mostra os contadores atuais que a API oferece no perfil e nas faixas
(reproduções, curtidas, comentários e reposts). A API pública consultada não tem
um endpoint de analytics histórico; o painel não promete alcance por período nem
dados demográficos.

- OAuth 2.1 Authorization Code com PKCE; callback: `<public_url>/soundcloud/callback`.
- Configure `soundcloud_client_id` no `qg.config.json` (ou `QG_SOUNDCLOUD_CLIENT_ID`)
  e o client secret em `/opt/data/secrets/qg-soundcloud-client-secret`
  (ou `QG_SOUNDCLOUD_CLIENT_SECRET`). Registre exatamente o callback acima no app
  SoundCloud. O segredo e os tokens não ficam no repositório.
- Tokens OAuth ficam em `qg-soundcloud-token.json` dentro de `QG_SECRETS_DIR`;
  o fluxo pendente de PKCE fica em `qg-soundcloud-flow.json`. Ambos são gravados
  com permissão `0600`; desconectar revoga o token no SoundCloud e apaga os arquivos.
- O áudio é enviado como corpo binário ao QG e repassado ao SoundCloud sem base64,
  usando armazenamento temporário em disco. O limite do QG é 4 GB, igual ao limite
  documentado pelo SoundCloud; o proxy público pode impor um limite menor.
- As listas seguem `next_href` com paginação ligada, limitadas a 10 páginas por
  carregamento para evitar uma varredura sem limite de contas muito grandes.

## Guarda-roupa (aba `guardaroupa`)

`whering.py` · espelho em `/opt/data/wardrobe/anapbastos` (`QG_WARDROBE_DIR` move):

- **Leitura** — `pieces.json` + `summary.json` do `/opt/data/scripts/whering_sync.py`
  (a API pública da Whering, perfil `anapbastos`). Nada é digitado à mão: o botão
  `↻ sincronizar` roda o script e relê.
- **Miniaturas** — `GET /api/whering/thumb/<id>` (webp 360px) e `/api/whering/img/<id>`
  (cheia). As duas aceitam `?t=<token>` porque o `<img>` não manda header; a imagem
  vem do `img/` local quando existe, senão é baixada da Whering e guardada em
  `cache/` (miniatura em `cache/thumbs/`, PIL do venv de health).
- **Login** — `POST /api/whering/login` recebe só o `refreshToken` que o navegador
  obteve do `identitytoolkit` da Whering (email+senha, no cliente), troca por um
  `id_token`, confere o `user_id` contra `PCOvgx9CW3ffWdEYmBsXfMZzZpC2` e grava em
  `/opt/data/secrets/whering-token.json` (0600). `POST /api/whering/logout` apaga.
  O `id_token` (1 h) é renovado por `securetoken.googleapis.com`; a chave web do
  projeto vai no payload (`fb_key`) porque é pública (está no JS do site deles).
  O CSP do app precisa de `connect-src https://identitytoolkit.googleapis.com`.
- **Adicionar** — `POST /api/whering/create` com `{filename, data (base64), fields}`:
  sobe a foto pro Firebase Storage deles (`piece_images/qg-<uuid>.<ext>`, a mesma
  pasta do app) e faz `POST /piece` **só com `image_url`** — o Whering tira o fundo
  e classifica sozinho (`tax`, cores, atributos em ~15 s). Marca, preço, ocasião e
  notas vão por `PATCH /piece/<id>` (a API ignora `piece_category`; o tipo quem
  decide é a classificação deles). Depois do create o servidor dispara um sync em
  segundo plano, então a peça aparece no grid sozinha.
- **Apagar** — `DELETE /piece/<id>` + remoção do espelho local (senão a peça volta
  no próximo load). Testado ponta a ponta: criar → conferir `bg_removed` → apagar.
- Ao apagar, a peça sai também do espelho local (senão ela voltaria no próximo
  `/api/whering`); a confirmação é um `confirm()` no card de detalhe.

## Zap (aba `zap`)

Leitor do log do bridge do WhatsApp (`/opt/data/whatsapp-inbox/messages.jsonl`, ~45 MB,
150 mil linhas). **É só leitura** — o envio continua sendo pelo Hermes; o `zap.py` não
fala com o bridge.

- `zap.py` monta o índice **uma vez** e atualiza de forma incremental: o arquivo é
  append-only, então cada request lê só os bytes novos (medido: ~1 s no primeiro
  carregamento, 0 ms depois). Se o arquivo encolher ou o inode mudar, o índice é
  refeito. O índice fica em memória, no processo do servidor.
- Nome da conversa: `chat_name` → `sender_name` mais frequente → telefone
  (`sender_id` `@s.whatsapp.net`, formatado +55 …) → `contato …1234` / `canal …1234`.
- `GET /api/zap?days=30&only=all&q=` — lista de conversas com último preview, contagem
  na janela e “esperando há Xh” (só 1:1, última mensagem não é sua). `only`:
  `all`, `esperando`, `pessoas`, `grupos`. `days=0` = tudo.
- `GET /api/zap/chat?id=<chat_id>&limit=120&before=<ts_ms>` — a conversa em ordem
  cronológica; `has_more` + `before` paginam para trás (a UI usa “↑ anteriores”).
- `GET /api/zap/search?q=&days=` — busca no texto de todas as conversas.
- Documento (PDF/imagem), figurinha, áudio e enquete aparecem com rótulo
  (`📷 foto`, `🎤 áudio`, …); o `kind: other` é mensagem de sistema e sai sem rótulo.
- “Lido/não lido” **não existe** no log: o QG mostra o que chegou, não marca nada no
  WhatsApp da Ana.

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

## Docker

O projeto não tinha Dockerfile nem Compose. Agora há uma imagem simples baseada em
Python 3.12 (o servidor em si usa apenas a biblioteca padrão) e um exemplo em
`compose.yaml`. O Compose publica a porta só em `127.0.0.1:8792` e persiste os
dados em `./data`, montados em `/opt/data` dentro do container.

```bash
# Ajuste public_url e base_path em qg.config.json para o endereço desta instalação.
docker compose up --build -d
curl http://127.0.0.1:8792/qg/api/health
docker compose logs -f qg
```

Se usar outro arquivo de configuração, defina `QG_CONFIG` no Compose e monte-o
somente leitura. O login Google precisa de `public_url`, `base_path` e URI de callback coerentes com o endereço
público (`<public_url>/auth/callback`). O segredo OAuth deve ficar em
`./data/secrets/qg-google-client-secret`; o primeiro acesso cria também o segredo
de sessão nessa pasta. Não publique nem faça commit de `./data` ou `.env`.

Crie `.env` ao lado do Compose para integrações que usam variáveis de ambiente,
por exemplo `DEEPSEEK_API_KEY=...` (Roteiros) e `GOOGLE_MAPS_API_KEY=...` (rotas).
O Compose também permite usar o arquivo local `/opt/data/.env` no mount, como
compatibilidade com o setup Hermes.

### Configuração por ambiente

| Variável | Uso | Padrão |
|---|---|---|
| `QG_HOST`, `QG_PORT` | interface e porta do servidor | config JSON (`127.0.0.1`, `8792`) |
| `QG_CONFIG` | arquivo de configuração | `qg.config.json` junto ao código |
| `QG_DATA_DIR` | snapshot e dados persistidos do QG | `data/` junto ao código |
| `QG_SECRETS_DIR` | tokens/segredos OAuth, sessão e GitHub | `/opt/data/secrets` |
| `QG_HERMES_DATA` | raiz das fontes Hermes: `daily`, `health`, `tasks`, scripts | `/opt/data` |
| `QG_DAILY_DIR`, `QG_HEALTH_SCRIPTS` | sobrescrevem diretórios de fontes | abaixo de `QG_HERMES_DATA` |
| `QG_TODO_FILE`, `QG_CHECKED_DIR`, `QG_EMAIL_SCRIPT` | arquivo/lista de tarefas e script de e-mail | abaixo de `QG_HERMES_DATA` |
| `QG_WA_FILE`, `QG_WA_MEDIA_DIR` | histórico e mídia WhatsApp | `/opt/data/whatsapp-inbox/...` |
| `QG_MEDIAKIT_DIR`, `QG_EVENTS_DIR`, `QG_POSTS_DIR`, `QG_SHEETS_DIR`, `QG_WRITER_DIR` | dados dessas abas | pasta local do projeto |
| `QG_WARDROBE_DIR`, `QG_WHERING_TOKEN`, `QG_WHERING_SYNC` | espelho e sync do Whering | caminhos `/opt/data/...` |
| `QG_GITHUB_TOKEN_FILE`, `QG_HERMES_TOKEN`, `QG_ENV_FILE` | token GitHub, espelho Hermes, arquivo env do writer | caminhos `/opt/data/...` |
| `DEEPSEEK_API_KEY`, `GOOGLE_MAPS_API_KEY` | integrações externas | sem valor |

Sem os dados do Hermes montados, as áreas que os leem (clima, ciclo, tarefas,
e-mail, WhatsApp e Whering) ficam sem esses dados; o restante do app pode rodar.
Para obter essas integrações no Compose, monte a árvore Hermes real em `./data`
ou ajuste os caminhos `QG_*`. O sincronizador Whering e os jobs cron/watchdog são
externos ao repositório e não são executados pelo container. O token Google OAuth
e os dados/segredos devem ser mantidos no volume persistente.

## Rotina (aba `rotina`)

`routines.py` + `data/routines.json` + `data/routine_checks.json` (`QG_ROUTINES_DIR` move a raiz).

- Cada rotina mora num **período** (manhã / tarde / noite) ou em **qualquer hora** (vale o dia
  inteiro — Duolingo, etc.; aparece num bloco próprio embaixo das três colunas) e tem um **modo**:
  `dias` (dias fixos da semana, `dias: [1,3,5]`) ou `semana` (meta de N vezes por semana,
  `meta: 3`). No modo `semana` a rotina aparece **todo dia** até bater a meta —
  o contador é `2/3 na semana` — e volta no dia seguinte.
- Marcar é **1 check-in por dia** por rotina (`{"YYYY-MM-DD": [ids]}`). Marcar de novo desmarca.
  Dia futuro é recusado (`toggle` valida). A semana é segunda → domingo.
- `routines.build_state()` devolve `grupos` (o que aparece hoje por período, feitos por
  último), `resumo` (faltam N), `semana_atual` (feito/meta/pct), `ultimos7` (checks por dia)
  e `itens` (lista completa com `streak`, `feito_semana`, `pct28`). Streak = dias seguidos
  (modo `dias`) ou semanas seguidas batendo a meta (modo `semana`).
- Rotas: `POST /api/rotina/add` (`nome`, `periodo`, `modo`, `dias`|`meta`), `/update`
  (mesmos campos parciais), `/delete`, `/toggle` (`id`, `dia` opcional); todas devolvem
  `{"ok": true, "rotinas": …}` para o app re-renderizar sem refetch. `snap["rotinas"]` em
  `/api/state` é lido do arquivo a cada request (como o todo), não do snapshot de 30 min.
- A aba tem três blocos: **hoje** (cards por período, clique marca), **semana** (barra
  `feito de meta` + checks dos últimos 7 dias) e **editor** (chips de dia no modo `dias`,
  `− N× +` no modo `semana`, link para trocar de modo, `+` por período).
- Rotina **não** é tarefa do Notion: "On going" no Notion é guarda-chuva, não hábito
  diário. Não duplique rotina na lista do Notion.

![Aba Rotina](docs/screenshots/rotina.webp)

## Abas

- **Hoje** — saudação, clima (agora, máx/mín, janela de chuva, UV), sugestão de
  roupa/levar, próximas horas, próximo compromisso com hora de sair, agenda do
  dia, ciclo, lua, tarefas e resumo da caixa.
- **Agenda** — Google Calendar em 14 dias, semana ou mês, com rota, fase da lua e
  camada do ciclo em cada dia (menstruação prevista, janela fértil, ovulação, TPM).
- **Ciclo** — dia, fase, anel do ciclo, previsões, histórico, padrões de sintoma
  e a leitura completa (mesmo texto do relatório diário).
- **Tarefas** — agenda + lista do Notion (TO DO / Kanban life) numa página só, em cinco
  visões (dia, 3 dias, semana, 14 dias, mês), com arrastar, prazo e tags no card;
  concluir salva no NAS e arquiva a página no Notion.
- **Rotina** — hábitos por período do dia (manhã/tarde/noite) ou sem período (qualquer hora), em dias fixos da semana
  ou meta de N×/semana; marca feito no dia e mostra streak, progresso da semana e os
  últimos 7 dias.
- **Trânsitos** — planetas com desenho, significado e leitura do signo atual (mais
  os 12 signos de cada planeta), lua, eclipses, trânsitos do dia e aspectos de fundo.
- **Eventos** — cadastro de rolê (título, data, hora, duração, local), mídia no
  NAS, parâmetros do post e publicação em `anabastos.me/dj` por PR, com caderno
  de brainstorm e referências musicais (Tidal, Spotify, YouTube, SoundCloud).
- **Mídia kit** — logos, fotos, vídeos e presskit no NAS, dedupe por sha256,
  miniaturas e um check por arquivo ("aparece no site", marcado por padrão) pra
  publicar/tirar sem apagar. Também importa fotos do Google Drive.
- **SoundCloud** — conta conectada, contadores do perfil e das faixas, e envio de mix
  sem base64 (stream até 4 GB).
- **Música** — aba nova: sub-abas **DJ** (SoundCloud, mídia kit, eventos) e **Tabs**.
  A aba **Posts DJ** foi removida (o Eventos publica o post), mas os endpoints
  `POST /api/posts/*` seguem no servidor:
  capa e publicação por PR (com o mesmo merge de `eventos.json` da aba Eventos).
- **Tabs** — tabs de violão, sheets de teclado e cifras de ukulele: link ou PDF
  (no NAS), com filtro por tags.
- **Roteiros** — content writer: projeto + conversa, e o roteiro em markdown vai
  sendo reescrito a cada mensagem.
- **Guarda-roupa** — as peças do Whering com miniatura, busca, filtros (categoria,
  cor, favoritas, nunca usadas) e detalhe com "abrir na Whering"; com o Google
  conectado, apaga a peça de verdade (e adiciona, quando o envio de foto estiver
  resolvido).
- **Inbox** — e-mails das 3 contas (24 h) e WhatsApp (no vácuo + conversas).
- **Zap** — o WhatsApp inteiro para ler: conversas, busca no texto, filtros e a
  thread em bolhas. Só leitura (ver seção própria).

## Eventos (aba `eventos`)

Um evento é uma pasta em `data/events/<id>/` (volume do NAS, `data/` é gitignored):

```
event.json   dados + parâmetros do post no site
notes.md     caderno de brainstorm (autosave a cada 1 s de pausa)
refs.json    referências musicais (plataforma detectada pelo domínio)
media/       originais — imagens, vídeos, áudios
```

- **Agenda**: `events.calendar_insert()` cria o evento no Google Calendar com
  hora + duração (`calendar.events`, escrita). Sem token, o evento fica salvo com
  `calendar.status = pendente` e a aba mostra o convite para conectar o Google;
  o botão *lançar na agenda agora* tenta de novo.
- **Mídia**: upload em base64 por `POST /api/events/media` (limite 60 MB/arquivo),
  os arquivos **não saem do NAS** — só imagens (e vídeo/áudio até 20 MB) são
  copiados pro repo na hora de publicar; o resto fica listado em `publish.skipped`.
- **Publicação**: `POST /api/events/publish` cria/atualiza o branch
  `evento/<slug>-<aaaammdd>` em `site_repo`, commita a mídia em
  `dj/assets/eventos/<slug>/` e a entrada nova em `dj/content/eventos.json`
  (append — o site faz `reverse()`, então o mais novo aparece primeiro), e abre
  **um PR** (nunca push em `master`). Republicar atualiza a mesma entrada pelo
  campo `id` e reaproveita o PR aberto.
- **Caderno**: texto livre por evento + referências (`title`, `artist`, `url`,
  `note`) com ícone por plataforma. Nada disso é publicado no site.
- Token do GitHub: `/opt/data/secrets/github-token` (escopo `repo`), usado pela
  API REST — o container não precisa do `gh` no PATH.

## Posts (`posts.py`) — backend do Eventos

`posts.py` · dados em `data/posts/<id>/` (`post.json` + `media/`, `QG_POSTS_DIR` move).

Sem aba própria desde que o Eventos absorveu a publicação. O post é o mesmo registro
do evento (`title`, `date`, `site`, `media`, `publish`), de propósito: a publicação usa `events.publish_record()` e `events.build_entry()`, então
existe **um** código de PR no app. O que ele não tem é agenda, duração, caderno e
referências — é só o que o site lê.

- `POST /api/posts/create|update|delete|media|media/delete|publish` e
  `GET /api/posts` (lista + `content_tags` + repo do site); a mídia sai em
  `GET /api/posts/media/<id>/<arquivo>` (cookie ou `?t=`, como a de evento).
- **Mídia** em base64 (limite 60 MB/arquivo) no NAS; no publish só vão imagens (e
  vídeo/áudio até 20 MB), o resto fica em `publish.skipped`.
- **Publicação**: branch `post/<slug>-<aaaammdd>` em `site_repo`, mídia em
  `dj/assets/eventos/<slug>/` e a entrada em `dj/content/eventos.json` (append, o site
  faz `reverse()`), sempre por PR. Republicar atualiza a entrada pelo `id` no mesmo PR.
- **Capa e galeria**: a estrela no card escolhe a capa (`image`). Com mais de uma
  imagem publicada a entrada ganha `images[]` (o site dá prioridade e monta o grid).
- O `slug` da pasta trava no primeiro publish (`publish.slug`): renomear o post depois
  não espalha a mídia num diretório novo.
- `genero` e `content` sempre saem como lista na entrada — o `dj/script.js` faz
  `e.content.length` direto e um campo faltando quebrava o Feed inteiro.
