export type ContactStatus = "active" | "opted_out" | "invalid_number" | "blocked";

export interface Contact {
  id: string;
  phone_e164: string;
  full_name: string | null;
  bairro: string | null;
  regiao: string | null;
  lideranca: string | null;
  tags: string[];
  status: ContactStatus;
  opt_in_source: string | null;
  opt_out_at: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ContactInteraction {
  id: string;
  contact_id: string;
  campaign_id: string | null;
  campaign_name: string | null;
  direction: "inbound" | "outbound";
  interaction_type: string;
  content: string | null;
  created_at: string;
}

export interface TemplateComponent {
  type: string;
  format?: string;
  text?: string;
  buttons?: { type: string; text: string; payload?: string }[];
}

export interface WhatsAppTemplate {
  id: string;
  meta_template_id: string;
  name: string;
  language: string;
  category_meta: "UTILITY" | "MARKETING" | "AUTHENTICATION" | string;
  status: "APPROVED" | "PENDING" | "REJECTED" | "PAUSED" | string;
  components: TemplateComponent[];
  last_synced_at: string;
}

export interface SegmentFilter {
  bairros: string[];
  regioes: string[];
  liderancas: string[];
  tags: string[];
  status?: string | null;
  search?: string | null;
}

export interface Campaign {
  id: string;
  name: string;
  template_id: string;
  template_name: string;
  category_meta: string;
  template_language: string;
  template_components?: TemplateComponent[];
  segment_filter: SegmentFilter;
  batch_size: number;
  interval_minutes: number;
  daily_limit: number;
  status: "draft" | "scheduled" | "running" | "paused" | "completed" | "cancelled";
  scheduled_at: string | null;
  last_batch_at: string | null;
  total_targeted: number;
  created_at: string;
  queued_count?: number;
  sent_count?: number;
  delivered_count?: number;
  read_count?: number;
  replied_count?: number;
  failed_count?: number;
}

export interface DashboardMetrics {
  dry_run_mode: boolean;
  contacts: {
    total: number;
    active: number;
    opted_out: number;
    invalid_number: number;
    blocked: number;
  };
  warmup: {
    current_tier_limit: number;
    quality_rating: string;
    sent_today: number;
    remaining_today: number;
    usage_pct: number;
  };
  funnel: {
    targeted: number;
    sent: number;
    delivered: number;
    read: number;
    replied: number;
    failed: number;
    queued: number;
  };
  distribution: {
    by_regiao: { name: string; count: number }[];
    by_bairro: { name: string; count: number }[];
  };
  campaigns: {
    id: string;
    name: string;
    status: string;
    total_targeted: number;
    created_at: string;
  }[];
}
