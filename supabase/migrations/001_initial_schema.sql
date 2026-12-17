-- =============================================================================
-- CRM Político/Pessoal & Motor WhatsApp Cloud API — Schema Inicial + RLS
-- =============================================================================

-- Extensões úteis
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- 1. Perfis de Acesso (RBAC)
CREATE TABLE IF NOT EXISTS profiles (
  id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'operator')) DEFAULT 'operator',
  created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 2. Base de Contatos (50.000+ cidadãos)
CREATE TABLE IF NOT EXISTS contacts (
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

CREATE INDEX IF NOT EXISTS idx_contacts_status ON contacts(status);
CREATE INDEX IF NOT EXISTS idx_contacts_bairro ON contacts(bairro);
CREATE INDEX IF NOT EXISTS idx_contacts_regiao ON contacts(regiao);
CREATE INDEX IF NOT EXISTS idx_contacts_lideranca ON contacts(lideranca);
CREATE INDEX IF NOT EXISTS idx_contacts_tags ON contacts USING GIN(tags);
CREATE INDEX IF NOT EXISTS idx_contacts_name_trgm ON contacts USING GIN(full_name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_contacts_phone_trgm ON contacts USING GIN(phone_e164 gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_contacts_created_at ON contacts(created_at DESC);

-- 3. Templates Sincronizados da Meta
CREATE TABLE IF NOT EXISTS templates (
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
CREATE TABLE IF NOT EXISTS campaigns (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL,
  template_id UUID NOT NULL REFERENCES templates(id),
  segment_filter JSONB NOT NULL DEFAULT '{}'::jsonb, -- Filtros salvos (bairros, tags, regiões)
  batch_size INT NOT NULL DEFAULT 250,               -- Qtd por lote
  interval_minutes INT NOT NULL DEFAULT 30,          -- Intervalo entre lotes
  daily_limit INT NOT NULL DEFAULT 1000,             -- Trava de warm-up/tier
  status TEXT NOT NULL CHECK (status IN ('draft', 'scheduled', 'running', 'paused', 'completed', 'cancelled')) DEFAULT 'draft',
  scheduled_at TIMESTAMPTZ,
  last_batch_at TIMESTAMPTZ,
  total_targeted INT DEFAULT 0,
  created_by UUID REFERENCES profiles(id),
  created_at TIMESTAMPTZ DEFAULT NOW(),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_campaigns_status_scheduled ON campaigns(status, scheduled_at);

-- 5. Fila e Rastreamento Individual por Mensagem
CREATE TABLE IF NOT EXISTS campaign_messages (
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

CREATE INDEX IF NOT EXISTS idx_cm_campaign_status ON campaign_messages(campaign_id, status);
CREATE INDEX IF NOT EXISTS idx_cm_meta_id ON campaign_messages(meta_message_id);
CREATE INDEX IF NOT EXISTS idx_cm_contact ON campaign_messages(contact_id);
CREATE INDEX IF NOT EXISTS idx_cm_sent_at ON campaign_messages(sent_at);

-- 6. Histórico de Respostas e Eventos de Opt-out
CREATE TABLE IF NOT EXISTS contact_interactions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  contact_id UUID NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
  campaign_id UUID REFERENCES campaigns(id),
  direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
  interaction_type TEXT NOT NULL,  -- 'reply' | 'opt_out_button' | 'opt_out_keyword' | 'auto_reply'
  content TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ci_contact_created ON contact_interactions(contact_id, created_at DESC);

-- 7. Configuração de Warm-up e Saúde do Número
CREATE TABLE IF NOT EXISTS whatsapp_settings (
  id INT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  current_tier_limit INT NOT NULL DEFAULT 250, -- 250 -> 1000 -> 10000 -> 100000
  quality_rating TEXT DEFAULT 'GREEN',
  auto_reply_enabled BOOLEAN DEFAULT TRUE,
  auto_reply_text TEXT DEFAULT 'Recebemos sua mensagem! Nossa equipe do gabinete vai analisar e retornar assim que possível.',
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Seed singleton de configuração inicial
INSERT INTO whatsapp_settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- =============================================================================
-- Funções & Triggers Utilitárias
-- =============================================================================

CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_contacts_updated_at ON contacts;
CREATE TRIGGER trg_contacts_updated_at
  BEFORE UPDATE ON contacts
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_campaigns_updated_at ON campaigns;
CREATE TRIGGER trg_campaigns_updated_at
  BEFORE UPDATE ON campaigns
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_campaign_messages_updated_at ON campaign_messages;
CREATE TRIGGER trg_campaign_messages_updated_at
  BEFORE UPDATE ON campaign_messages
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_whatsapp_settings_updated_at ON whatsapp_settings;
CREATE TRIGGER trg_whatsapp_settings_updated_at
  BEFORE UPDATE ON whatsapp_settings
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Criação automática de profile ao cadastrar usuário no Supabase Auth
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  INSERT INTO public.profiles (id, full_name, role)
  VALUES (
    NEW.id,
    COALESCE(NEW.raw_user_meta_data ->> 'full_name', NEW.email, 'Assessor'),
    CASE
      WHEN (NEW.raw_user_meta_data ->> 'role') IN ('admin', 'operator')
      THEN NEW.raw_user_meta_data ->> 'role'
      ELSE 'operator'
    END
  )
  ON CONFLICT (id) DO NOTHING;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
  AFTER INSERT ON auth.users
  FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- Hierarquia monotônica para status de mensagens (Regra 4 do SPEC.md)
CREATE OR REPLACE FUNCTION public.campaign_message_status_rank(status_val TEXT)
RETURNS INT
LANGUAGE sql
IMMUTABLE
AS $$
  SELECT CASE status_val
    WHEN 'queued' THEN 1
    WHEN 'sent' THEN 2
    WHEN 'delivered' THEN 3
    WHEN 'read' THEN 4
    WHEN 'replied' THEN 5
    WHEN 'failed' THEN 0
    ELSE -1
  END;
$$;

-- Opções distintas para filtros de segmentação
CREATE OR REPLACE FUNCTION public.get_contact_filter_options()
RETURNS JSONB
LANGUAGE sql
STABLE
AS $$
  SELECT jsonb_build_object(
    'bairros', COALESCE((SELECT jsonb_agg(b ORDER BY b) FROM (SELECT DISTINCT bairro AS b FROM contacts WHERE bairro IS NOT NULL AND bairro <> '') sub_b), '[]'::jsonb),
    'regioes', COALESCE((SELECT jsonb_agg(r ORDER BY r) FROM (SELECT DISTINCT regiao AS r FROM contacts WHERE regiao IS NOT NULL AND regiao <> '') sub_r), '[]'::jsonb),
    'liderancas', COALESCE((SELECT jsonb_agg(l ORDER BY l) FROM (SELECT DISTINCT lideranca AS l FROM contacts WHERE lideranca IS NOT NULL AND lideranca <> '') sub_l), '[]'::jsonb),
    'tags', COALESCE((SELECT jsonb_agg(t ORDER BY t) FROM (SELECT DISTINCT unnest(tags) AS t FROM contacts WHERE array_length(tags, 1) > 0) sub_t), '[]'::jsonb)
  );
$$;

-- Funções de apoio RBAC para políticas RLS
CREATE OR REPLACE FUNCTION public.get_user_role()
RETURNS TEXT
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT role FROM public.profiles WHERE id = auth.uid();
$$;

CREATE OR REPLACE FUNCTION public.is_admin()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.profiles WHERE id = auth.uid() AND role = 'admin'
  );
$$;

-- =============================================================================
-- Row Level Security (RLS) — Regra 6 (admin vs. operator)
-- =============================================================================

ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaigns ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE contact_interactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE whatsapp_settings ENABLE ROW LEVEL SECURITY;

-- PROFILES
DROP POLICY IF EXISTS "profiles_select_self_or_admin" ON profiles;
CREATE POLICY "profiles_select_self_or_admin" ON profiles
  FOR SELECT TO authenticated
  USING (id = auth.uid() OR public.is_admin());

DROP POLICY IF EXISTS "profiles_update_admin_only" ON profiles;
CREATE POLICY "profiles_update_admin_only" ON profiles
  FOR UPDATE TO authenticated
  USING (public.is_admin())
  WITH CHECK (public.is_admin());

-- CONTACTS (operator lê/cria/edita; apenas admin exclui)
DROP POLICY IF EXISTS "contacts_select_staff" ON contacts;
CREATE POLICY "contacts_select_staff" ON contacts
  FOR SELECT TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "contacts_insert_staff" ON contacts;
CREATE POLICY "contacts_insert_staff" ON contacts
  FOR INSERT TO authenticated
  WITH CHECK (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "contacts_update_staff" ON contacts;
CREATE POLICY "contacts_update_staff" ON contacts
  FOR UPDATE TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'))
  WITH CHECK (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "contacts_delete_admin_only" ON contacts;
CREATE POLICY "contacts_delete_admin_only" ON contacts
  FOR DELETE TO authenticated
  USING (public.is_admin());

-- TEMPLATES (staff lê; apenas admin sincroniza/altera)
DROP POLICY IF EXISTS "templates_select_staff" ON templates;
CREATE POLICY "templates_select_staff" ON templates
  FOR SELECT TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "templates_write_admin_only" ON templates;
CREATE POLICY "templates_write_admin_only" ON templates
  FOR ALL TO authenticated
  USING (public.is_admin())
  WITH CHECK (public.is_admin());

-- CAMPAIGNS (operator cria/edita apenas drafts próprios; admin controla tudo)
DROP POLICY IF EXISTS "campaigns_select_staff" ON campaigns;
CREATE POLICY "campaigns_select_staff" ON campaigns
  FOR SELECT TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "campaigns_insert_admin_or_operator_draft" ON campaigns;
CREATE POLICY "campaigns_insert_admin_or_operator_draft" ON campaigns
  FOR INSERT TO authenticated
  WITH CHECK (
    public.is_admin()
    OR (
      public.get_user_role() = 'operator'
      AND status = 'draft'
      AND (created_by IS NULL OR created_by = auth.uid())
    )
  );

DROP POLICY IF EXISTS "campaigns_update_admin_or_operator_draft" ON campaigns;
CREATE POLICY "campaigns_update_admin_or_operator_draft" ON campaigns
  FOR UPDATE TO authenticated
  USING (
    public.is_admin()
    OR (
      public.get_user_role() = 'operator'
      AND status = 'draft'
      AND created_by = auth.uid()
    )
  )
  WITH CHECK (
    public.is_admin()
    OR (
      public.get_user_role() = 'operator'
      AND status = 'draft'
      AND created_by = auth.uid()
    )
  );

DROP POLICY IF EXISTS "campaigns_delete_admin_only" ON campaigns;
CREATE POLICY "campaigns_delete_admin_only" ON campaigns
  FOR DELETE TO authenticated
  USING (public.is_admin());

-- CAMPAIGN MESSAGES (staff lê; escrita apenas admin / service_role)
DROP POLICY IF EXISTS "campaign_messages_select_staff" ON campaign_messages;
CREATE POLICY "campaign_messages_select_staff" ON campaign_messages
  FOR SELECT TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "campaign_messages_write_admin_only" ON campaign_messages;
CREATE POLICY "campaign_messages_write_admin_only" ON campaign_messages
  FOR ALL TO authenticated
  USING (public.is_admin())
  WITH CHECK (public.is_admin());

-- CONTACT INTERACTIONS (staff lê e insere notas/registros; apenas admin altera/exclui)
DROP POLICY IF EXISTS "contact_interactions_select_staff" ON contact_interactions;
CREATE POLICY "contact_interactions_select_staff" ON contact_interactions
  FOR SELECT TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "contact_interactions_insert_staff" ON contact_interactions;
CREATE POLICY "contact_interactions_insert_staff" ON contact_interactions
  FOR INSERT TO authenticated
  WITH CHECK (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "contact_interactions_update_admin_only" ON contact_interactions;
CREATE POLICY "contact_interactions_update_admin_only" ON contact_interactions
  FOR UPDATE TO authenticated
  USING (public.is_admin())
  WITH CHECK (public.is_admin());

DROP POLICY IF EXISTS "contact_interactions_delete_admin_only" ON contact_interactions;
CREATE POLICY "contact_interactions_delete_admin_only" ON contact_interactions
  FOR DELETE TO authenticated
  USING (public.is_admin());

-- WHATSAPP SETTINGS (staff lê; apenas admin altera warm-up/auto-reply)
DROP POLICY IF EXISTS "whatsapp_settings_select_staff" ON whatsapp_settings;
CREATE POLICY "whatsapp_settings_select_staff" ON whatsapp_settings
  FOR SELECT TO authenticated
  USING (public.get_user_role() IN ('admin', 'operator'));

DROP POLICY IF EXISTS "whatsapp_settings_write_admin_only" ON whatsapp_settings;
CREATE POLICY "whatsapp_settings_write_admin_only" ON whatsapp_settings
  FOR ALL TO authenticated
  USING (public.is_admin())
  WITH CHECK (public.is_admin());
