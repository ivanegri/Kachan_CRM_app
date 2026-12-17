Para tirar o **CRM Político/Pessoal** do papel no **Google Antigravity** sem retrabalho nem gargalos quando os 50.000 contatos entrarem em produção, o segredo é separar a **interface web** do **motor pesado de disparos e webhooks** desde o primeiro commit e alimentar o Antigravity com um `SPEC.md` fechado antes de gerar qualquer tela.

---

## 1. Arquitetura e Stack Recomendada

| Camada | Tecnologia | Papel no Sistema |
| --- | --- | --- |
| **Frontend (CRM)** | Next.js 15 (App Router, TypeScript, Tailwind CSS, shadcn/ui, Recharts) | Interface do gabinete, filtros de segmentação, agendador de campanhas e dashboard executivo. |
| **Banco & Auth** | Supabase (PostgreSQL + Auth + RLS) | Armazenamento dos 50k contatos, campanhas, métricas e controle de acesso (Admin vs. Assessor). |
| **API & Motor de Filas** | FastAPI (Python 3.12) + `httpx` + `pandas` + Redis + `arq` | Higienização de planilhas 50k em memória, envio cadenciado para a Meta Cloud API e absorção de rajadas de webhooks. |
| **Infraestrutura** | Docker Compose na VPS + Reverse Proxy (Caddy ou Nginx com SSL) | Isolamento dos containers (`web`, `api`, `worker`, `redis`) com deploy previsível e baixo consumo de RAM. |

**Por que não fazer tudo dentro do Next.js (API Routes)?**
Quando você dispara para 10.000 pessoas, a Meta envia dezenas de milhares de webhooks (`sent`, `delivered`, `read`) em poucos minutos. O FastAPI + Redis recebe o webhook, devolve `HTTP 200` em milissegundos e grava tudo no PostgreSQL em lote (*batch update*) sem travar o painel do vereador.

---

## 2. Estrutura do Repositório (Monorepo)

Crie a pasta do projeto com esta estrutura antes de iniciar o primeiro prompt no Antigravity:

```text
crm-mandato/
├── SPEC.md                        # Regras de negócio e arquitetura (contexto fixo do Antigravity)
├── docker-compose.yml             # Orquestração: web, api, worker, redis
├── .env.example                   # Variáveis de ambiente documentadas
├── supabase/
│   └── migrations/
│       └── 001_initial_schema.sql # Tabelas, índices e políticas RLS
├── apps/
│   ├── web/                       # Next.js 15 + shadcn/ui (Painel CRM)
│   └── api/                       # FastAPI + Pandas + Worker ARQ
│       ├── app/
│       │   ├── main.py            # Endpoints (import, sync templates, webhook Meta)
│       │   ├── worker.py          # Jobs de disparo cadenciado e ingestão de webhooks
│       │   ├── services/
│       │   │   ├── meta_client.py # Cliente async httpx para WhatsApp Cloud API
│       │   │   └── sanitizer.py   # Higienização Pandas para E.164 (Brasil)
│       │   └── core/
│       │       └── config.py
│       └── requirements.txt

```

---

## 3. Modelagem do Banco de Dados (`001_initial_schema.sql`)

Salve este schema em `supabase/migrations/001_initial_schema.sql` antes de gerar o código. Ele já traz índices otimizados para 50k linhas, trava contra envio duplicado na mesma campanha e rastreamento de categoria real da Meta.

```sql
-- Extensões úteis
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- 1. Perfis de Acesso (RBAC)
CREATE TABLE profiles (
  id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'operator')) DEFAULT 'operator',
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Base de Contatos (50.000+ cidadãos)
CREATE TABLE contacts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone_e164 TEXT NOT NULL UNIQUE, -- Formato obrigatório: 5511999999999
  full_name TEXT,
  bairro TEXT,
  regiao TEXT,                     -- Ex: Centro, Eloy Chaves, Ponte São João, Vetor Oeste
  lideranca TEXT,                  -- Quem indicou / núcleo político
  tags TEXT[] DEFAULT '{}',        -- Ex: {'saude', 'esporte', 'evento_2026'}
  status TEXT NOT NULL CHECK (status IN ('active', 'opted_out', 'invalid_number', 'blocked')) DEFAULT 'active',
  opt_in_source TEXT,              -- Origem declarada pelo gabinete
  opt_out_at TIMESTAMPTZ,
  notes TEXT,
  metadata JSONB DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_contacts_status ON contacts(status);
CREATE INDEX idx_contacts_bairro ON contacts(bairro);
CREATE INDEX idx_contacts_regiao ON contacts(regiao);
CREATE INDEX idx_contacts_tags ON contacts USING GIN(tags);
CREATE INDEX idx_contacts_name_trgm ON contacts USING GIN(full_name gin_trgm_ops);

-- 3. Templates Sincronizados da Meta
CREATE TABLE templates (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  meta_template_id TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  language TEXT NOT NULL DEFAULT 'pt_BR',
  category_meta TEXT NOT NULL,     -- UTILITY | MARKETING | AUTHENTICATION (real atribuída pela Meta)
  status TEXT NOT NULL,            -- APPROVED | PENDING | REJECTED | PAUSED
  components JSONB NOT NULL,
  last_synced_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. Campanhas & Controle de Cadência
CREATE TABLE campaigns (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  template_id UUID NOT NULL REFERENCES templates(id),
  segment_filter JSONB NOT NULL DEFAULT '{}'::jsonb, -- Filtros salvos (bairros, tags, regiões)
  batch_size INT NOT NULL DEFAULT 250,               -- Qtd por lote
  interval_minutes INT NOT NULL DEFAULT 30,          -- Intervalo entre lotes
  daily_limit INT NOT NULL DEFAULT 1000,             -- Trava de warm-up/tier
  status TEXT NOT NULL CHECK (status IN ('draft', 'scheduled', 'running', 'paused', 'completed', 'cancelled')) DEFAULT 'draft',
  scheduled_at TIMESTAMPTZ,
  total_targeted INT DEFAULT 0,
  created_by UUID REFERENCES profiles(id),
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 5. Fila e Rastreamento Individual por Mensagem
CREATE TABLE campaign_messages (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  campaign_id UUID NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
  contact_id UUID NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
  meta_message_id TEXT UNIQUE,     -- wamid.HBgM... retornado pela Meta
  status TEXT NOT NULL CHECK (status IN ('queued', 'sent', 'delivered', 'read', 'replied', 'failed')) DEFAULT 'queued',
  error_code TEXT,
  error_message TEXT,
  sent_at TIMESTAMPTZ,
  delivered_at TIMESTAMPTZ,
  read_at TIMESTAMPTZ,
  replied_at TIMESTAMPTZ,
  updated_at TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE(campaign_id, contact_id)  -- Impede disparo duplicado na mesma campanha
);

CREATE INDEX idx_cm_campaign_status ON campaign_messages(campaign_id, status);
CREATE INDEX idx_cm_meta_id ON campaign_messages(meta_message_id);
CREATE INDEX idx_cm_contact ON campaign_messages(contact_id);

-- 6. Histórico de Respostas e Eventos de Opt-out
CREATE TABLE contact_interactions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  contact_id UUID NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
  campaign_id UUID REFERENCES campaigns(id),
  direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
  interaction_type TEXT NOT NULL,  -- 'reply' | 'opt_out_button' | 'opt_out_keyword' | 'auto_reply'
  content TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 7. Configuração de Warm-up e Saúde do Número
CREATE TABLE whatsapp_settings (
  id INT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  current_tier_limit INT NOT NULL DEFAULT 250, -- 250 -> 1000 -> 10000 -> 100000
  quality_rating TEXT DEFAULT 'GREEN',
  auto_reply_enabled BOOLEAN DEFAULT TRUE,
  auto_reply_text TEXT DEFAULT 'Recebemos sua mensagem! Nossa equipe do gabinete vai analisar e retornar assim que possível.',
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

```

---

## 4. Arquivo Mestre para Colar no Antigravity (`SPEC.md`)

Crie o arquivo `SPEC.md` na raiz do workspace do Antigravity com o conteúdo abaixo. Em todo prompt, referencie *"Siga estritamente o `SPEC.md`"*.

```markdown
# SPEC — CRM Político/Pessoal & Motor WhatsApp Cloud API

## Contexto do Produto
Sistema web exclusivo para gestão de base de 50.000+ contatos de um gabinete parlamentar em Jundiaí/SP, com segmentação territorial, higienização de planilhas, sincronização de templates da Meta, disparos cadenciados (throttling) e rastreamento completo via Webhooks oficiais.

## Stack Obrigatória
- Frontend (`apps/web`): Next.js 15 (App Router), TypeScript strict, Tailwind CSS, shadcn/ui, Recharts, Supabase SSR client.
- Backend & Worker (`apps/api`): Python 3.12, FastAPI, Pydantic v2, httpx (async), pandas, Redis, ARQ worker, supabase-py / asyncpg.
- Banco & Auth: Supabase PostgreSQL conforme `supabase/migrations/001_initial_schema.sql`.

## Regras Críticas de Engenharia (Não Negociáveis)
1. **Performance para 50k linhas:** Todas as listagens de contatos e mensagens devem usar paginação server-side (cursor ou offset/limit) e filtros diretamente no PostgreSQL. Nunca carregar todos os contatos no cliente.
2. **Formato de Telefone:** Todo número salvo em `contacts.phone_e164` deve estar normalizado no padrão brasileiro E.164 (`55` + DDD de 2 dígitos + `9` + 8 dígitos). Números fixos (8 dígitos começando com 2-5) ou inválidos devem ser descartados na importação e listados no relatório de erros.
3. **LGPD e Opt-out em 1 Clique:** Qualquer webhook inbound contendo payload de botão `OPT_OUT` ou texto normalizado igual a `SAIR`, `PARAR`, `CANCELAR` ou `DESCADASTRAR` deve atualizar imediatamente `contacts.status = 'opted_out'` e `opt_out_at = NOW()`. Nenhuma campanha pode incluir contatos cujo status seja diferente de `'active'`.
4. **Resiliência de Webhooks da Meta:**
   - Validar obrigatoriamente o header `X-Hub-Signature-256` com o `META_APP_SECRET`.
   - O endpoint `POST /webhooks/meta` deve apenas validar a assinatura, jogar o payload na fila Redis e retornar `200 OK` em menos de 500ms.
   - A atualização de status em `campaign_messages` deve respeitar hierarquia monotônica: `queued` -> `sent` -> `delivered` -> `read` -> `replied`. Nunca regredir um status (ex.: se `read` chegar antes de `delivered`, manter `read` e apenas preencher `delivered_at`).
5. **Segurança de Disparos (Warm-up & Erros):**
   - Respeitar `campaigns.batch_size`, `interval_minutes` e `daily_limit` somado ao `whatsapp_settings.current_tier_limit`.
   - Se a Meta retornar erro de número inexistente no WhatsApp (ex.: código `131026`), marcar automaticamente o contato como `invalid_number` para evitar custos futuros.
6. **RBAC:**
   - `admin`: acesso total (configurações Meta, warm-up, exclusão de base, criação/disparo de campanhas, gestão de usuários).
   - `operator` (assessor): visualização de dashboards, gestão de contatos/tags, criação de rascunhos de campanha (sem alterar configurações críticas da Meta ou limites de tier).

```

---

## 5. Roteiro de Execução no Antigravity (6 Sprints)

Execute um passo por vez. Só avance para o próximo passo depois de rodar o teste local e validar o critério de aceite.

1. **Inicializar Monorepo, Docker Compose e Banco:** Pré-requisito: projeto criado no Supabase e credenciais no .env.
**Prompt para o Antigravity:**

> Leia o `SPEC.md` e o `supabase/migrations/001_initial_schema.sql`. Crie o scaffold completo do monorepo: `apps/web` (Next.js 15 + Tailwind + shadcn/ui + cliente Supabase SSR), `apps/api` (FastAPI + Redis + worker ARQ com endpoint `/health`), `.env.example` e `docker-compose.yml` subindo `web`, `api`, `worker` e `redis`. Configure também as políticas de RLS no SQL para os papéis `admin` e `operator`.

**Critério de aceite:** `docker compose up --build` sobe sem erros, `/health` do FastAPI responde `{"status": "ok", "redis": "connected"}` e o login do Next.js conecta no Supabase Auth.


2. **Construir Gestão de Contatos e Segmentação Territorial:** Paginação server-side obrigatória para suportar 50k+ registros.
**Prompt para o Antigravity:**

> Seguindo o `SPEC.md`, crie no `apps/web` o layout principal com sidebar (Dashboard, Contatos, Importação, Templates, Campanhas, Configurações) e a tela `/contatos`. Implemente busca por nome/telefone, filtros combinados por `bairro`, `regiao`, `lideranca`, `tags` e `status`, paginação server-side (50 por página), contador exato do segmento filtrado e modal de edição/criação de contato com visualização do histórico em `contact_interactions`.

**Critério de aceite:** Inserir 10.000 contatos fictícios via seed SQL e confirmar que filtros combinados (ex.: bairro + tag + `status=active`) respondem em menos de 300ms.


3. **Implementar Pipeline de Importação e Higienização (50k):** Processamento via Pandas no FastAPI para não travar o navegador.
**Prompt para o Antigravity:**

> Crie no `apps/api` o serviço `sanitizer.py` (usando Pandas) e o endpoint `POST /contacts/import` recebendo CSV ou XLSX. O serviço deve: mapear colunas configuráveis, limpar caracteres especiais, normalizar celulares brasileiros para E.164 (`55` + DDD + 9 dígitos, inserindo o 9 quando ausente em celulares de 8 dígitos válidos), descartar telefones fixos/inválidos, deduplicar por telefone e fazer `UPSERT` em lotes de 1.000 no PostgreSQL preservando o status `opted_out` de quem já saiu. Retorne um resumo (inseridos, atualizados, duplicados, inválidos + CSV de erros para download). Crie a tela `/importar` no `apps/web` com mapeamento visual de colunas.

**Critério de aceite:** Subir uma planilha de teste com 50.000 linhas (misturando fixos, duplicados e formatos sujos) e concluir o upsert em menos de 30 segundos sem sobrescrever contatos marcados como `opted_out`.


4. **Conectar WhatsApp Cloud API e Sincronizar Templates:** Requer App na Meta, Phone Number ID, WABA ID e System User Token.
**Prompt para o Antigravity:**

> Implemente `apps/api/app/services/meta_client.py` usando `httpx.AsyncClient` para a Graph API v21+. Crie o endpoint `POST /templates/sync` que busca todos os templates da WABA na Meta, faz upsert na tabela `templates` salvando `category_meta` real e `status`, e exibe tudo na tela `/templates` do `apps/web` com badge visual destacando alertas quando a Meta classificou um template como `MARKETING` vs `UTILITY`, além de um preview estilo balão do WhatsApp.

**Critério de aceite:** Clicar em "Sincronizar Templates" puxa os templates reais da conta Meta (incluindo o `hello_world` padrão) e exibe corretamente categoria, idioma e status.


5. **Criar Motor de Campanhas, Cadência e Webhooks + Opt-out:** Etapa crítica: usar fila Redis/ARQ e máquina de estados monotônica.
**Prompt para o Antigravity:**

> Implemente o fluxo completo de campanhas seguindo as Regras 3, 4 e 5 do `SPEC.md`:
> 1. Wizard `/campanhas/nova` no `apps/web`: escolher template aprovado, aplicar filtros de segmento (mostrando total de contatos elegíveis `active` e estimativa de custo por categoria Meta), definir `batch_size`, `interval_minutes` e `daily_limit`, e agendar ou pausar.
> 2. Worker ARQ no `apps/api`: lê campanhas `running`, enfileira lotes respeitando o teto diário do `whatsapp_settings`, dispara via `meta_client.py`, grava `meta_message_id` e trata erro `131026` marcando `invalid_number`.
> 3. Webhooks `GET/POST /webhooks/meta`: validação do challenge e assinatura `X-Hub-Signature-256`, enfileiramento imediato no Redis (`200 OK` rápido), atualização de status sem regressão em `campaign_messages`, detecção automática de Opt-out (botão ou palavra-chave `SAIR`) atualizando `contacts.status = 'opted_out'`, e disparo opcional de resposta automática de triagem definida em `whatsapp_settings`.
> 
> 

**Critério de aceite:** Disparar campanha piloto para 5 números internos; confirmar entrega/leitura atualizando em tempo real; clicar em "Sair" em 1 número e verificar bloqueio instantâneo impedindo seleção em novas campanhas.


6. **Montar Dashboard Executivo e Preparar Deploy na VPS:** Validação final com piloto de 100 a 250 contatos antes do warm-up.
**Prompt para o Antigravity:**

> Crie a tela inicial `/` (Dashboard Executivo) no `apps/web` com: cards de saúde da base (Ativos, Opt-outs, Inválidos), indicador do Tier atual de Warm-up e cota usada hoje, funil interativo por campanha (Programados, Enviados, Entregues, Lidos, Respondidos, Falhas) com Recharts e distribuição de contatos por bairro/região de Jundiaí. Crie também um script `scripts/simulate_webhooks.py` no `apps/api` para testar carga de 5.000 webhooks simultâneos localmente e validar estabilidade antes de subir na VPS.

**Critério de aceite:** Teste de carga de 5.000 webhooks processado sem perda de eventos, CPU/RAM estáveis nos containers Docker e dashboard refletindo os números exatos do banco.


---

## 6. Travas de Produção (Revise antes do Go-Live)

* **Trava de ambiente (Sandbox vs. Produção):** Adicione uma variável `DRY_RUN_MODE=true` no worker do FastAPI. Durante todo o desenvolvimento e homologação com o gabinete, o sistema percorre a fila inteira, valida cadência e simula `meta_message_id` sem gastar um centavo na Meta.
* **Backup automático antes de cada importação:** Configure dump diário do PostgreSQL (ou Point-in-Time Recovery no Supabase) antes de o assessor começar a operar importações recorrentes.
* **Preservação irreversível de Opt-out:** Garanta nos testes automatizados que reimportar uma planilha antiga do gabinete **jamais** reative um cidadão que já clicou em sair. Essa é a principal proteção contra bloqueio de conta pela Meta.