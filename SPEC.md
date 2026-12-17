# SPEC — CRM Político/Pessoal & Motor WhatsApp Cloud API

## Contexto do Produto
Sistema web exclusivo para gestão de base de 50.000+ contatos de um gabinete parlamentar em Jundiaí/SP, com segmentação territorial, higienização de planilhas, sincronização de templates da Meta, disparos cadenciados (throttling) e rastreamento completo via Webhooks oficiais.

## Stack Obrigatória
- Frontend (`apps/web`): Next.js 15 (App Router), TypeScript strict, Tailwind CSS, shadcn/ui, Recharts, Supabase SSR client.
- Backend & Worker (`apps/api`): Python 3.12, FastAPI, Pydantic v2, httpx (async), pandas, Redis, ARQ worker, asyncpg.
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
7. **Trava de Produção (Sandbox vs. Produção & Preservação Irreversível de Opt-out):**
   - `DRY_RUN_MODE=true` mantém o worker percorrendo a fila inteira, validando cadência e simulando `meta_message_id` sem enviar chamadas pagas para a Meta.
   - Reimportar qualquer planilha **jamais** pode reativar ou alterar `status`/`opt_out_at` de um contato já marcado como `opted_out`.
