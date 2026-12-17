"use client";

import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, AlertTriangle, CheckCircle2, Flame, RefreshCw, ShieldOff, Users } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { DashboardMetrics } from "@/types/crm";

export const dynamic = "force-dynamic";

export default function DashboardPage() {
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [selectedCampaign, setSelectedCampaign] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadMetrics(campaignId = selectedCampaign) {
    setLoading(true);
    setError(null);
    try {
      const qs = campaignId ? `?campaign_id=${encodeURIComponent(campaignId)}` : "";
      const data = await apiFetch<DashboardMetrics>(`/dashboard/metrics${qs}`);
      setMetrics(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar métricas.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadMetrics(selectedCampaign);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCampaign]);

  const funnelData = metrics
    ? [
        { etapa: "Programados", total: metrics.funnel.targeted, color: "#64748b" },
        { etapa: "Enviados", total: metrics.funnel.sent, color: "#2563eb" },
        { etapa: "Entregues", total: metrics.funnel.delivered, color: "#0ea5e9" },
        { etapa: "Lidos", total: metrics.funnel.read, color: "#10b981" },
        { etapa: "Respondidos", total: metrics.funnel.replied, color: "#8b5cf6" },
        { etapa: "Falhas", total: metrics.funnel.failed, color: "#ef4444" },
      ]
    : [];

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Dashboard Executivo</h1>
            <p className="text-sm text-slate-500">
              Saúde da base territorial em Jundiaí/SP, cota de warm-up e funil das campanhas
            </p>
          </div>
          <Button variant="outline" onClick={() => loadMetrics()} disabled={loading}>
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Atualizar
          </Button>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {/* Cards de Saúde da Base */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium text-slate-600">Total na Base</CardTitle>
              <Users className="h-4 w-4 text-slate-500" />
            </CardHeader>
            <CardContent>
              <p className="text-2xl font-bold">{metrics?.contacts.total.toLocaleString("pt-BR") ?? "—"}</p>
              <p className="text-xs text-slate-500 mt-1">Cidadãos cadastrados</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium text-emerald-700">Ativos (Elegíveis)</CardTitle>
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            </CardHeader>
            <CardContent>
              <p className="text-2xl font-bold text-emerald-700">
                {metrics?.contacts.active.toLocaleString("pt-BR") ?? "—"}
              </p>
              <p className="text-xs text-slate-500 mt-1">Disponíveis para campanha</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium text-amber-700">Opt-outs (LGPD)</CardTitle>
              <ShieldOff className="h-4 w-4 text-amber-600" />
            </CardHeader>
            <CardContent>
              <p className="text-2xl font-bold text-amber-700">
                {metrics?.contacts.opted_out.toLocaleString("pt-BR") ?? "—"}
              </p>
              <p className="text-xs text-slate-500 mt-1">Bloqueio irreversível</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between pb-2">
              <CardTitle className="text-sm font-medium text-red-700">Inválidos (131026)</CardTitle>
              <AlertTriangle className="h-4 w-4 text-red-600" />
            </CardHeader>
            <CardContent>
              <p className="text-2xl font-bold text-red-700">
                {metrics?.contacts.invalid_number.toLocaleString("pt-BR") ?? "—"}
              </p>
              <p className="text-xs text-slate-500 mt-1">Sem WhatsApp ativo</p>
            </CardContent>
          </Card>
        </div>

        {/* Indicador de Warm-up e Cota Diária */}
        <Card>
          <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="flex items-center gap-2">
                <Flame className="h-5 w-5 text-orange-500" />
                Tier de Warm-up & Cota Diária
              </CardTitle>
              <CardDescription>
                Controle automático de cadência para proteger a reputação do número oficial
              </CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <Badge
                variant={
                  metrics?.warmup.quality_rating === "GREEN"
                    ? "success"
                    : metrics?.warmup.quality_rating === "YELLOW"
                    ? "warning"
                    : "destructive"
                }
              >
                Quality: {metrics?.warmup.quality_rating ?? "GREEN"}
              </Badge>
              <Badge variant="default">
                Tier: {metrics?.warmup.current_tier_limit.toLocaleString("pt-BR") ?? "250"} / dia
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            <div className="flex items-center justify-between text-sm mb-2">
              <span className="text-slate-600">
                Enviados hoje: <strong>{metrics?.warmup.sent_today.toLocaleString("pt-BR") ?? 0}</strong>
              </span>
              <span className="text-slate-600">
                Restantes hoje: <strong>{metrics?.warmup.remaining_today.toLocaleString("pt-BR") ?? 0}</strong> (
                {metrics?.warmup.usage_pct ?? 0}%)
              </span>
            </div>
            <div className="h-3 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full bg-primary transition-all"
                style={{ width: `${Math.min(100, metrics?.warmup.usage_pct ?? 0)}%` }}
              />
            </div>
          </CardContent>
        </Card>

        {/* Funil + Distribuição Territorial */}
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <Activity className="h-4 w-4 text-primary" />
                    Funil de Mensagens
                  </CardTitle>
                  <CardDescription>Acompanhamento em tempo real via Webhooks</CardDescription>
                </div>
                <Select
                  className="sm:w-56"
                  value={selectedCampaign}
                  onChange={(e) => setSelectedCampaign(e.target.value)}
                >
                  <option value="">Todas as campanhas</option>
                  {metrics?.campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </div>
            </CardHeader>
            <CardContent className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={funnelData} margin={{ top: 10, right: 16, left: 0, bottom: 10 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="etapa" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Bar dataKey="total" radius={[6, 6, 0, 0]}>
                    {funnelData.map((entry, idx) => (
                      <Cell key={`cell-${idx}`} fill={entry.color} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Distribuição por Região / Bairro (Ativos)</CardTitle>
              <CardDescription>Top regiões de Jundiaí com contatos elegíveis</CardDescription>
            </CardHeader>
            <CardContent className="h-80">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={metrics?.distribution.by_regiao ?? []}
                  layout="vertical"
                  margin={{ top: 5, right: 20, left: 20, bottom: 5 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis type="number" tick={{ fontSize: 12 }} />
                  <YAxis type="category" dataKey="name" width={110} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Bar dataKey="count" fill="#2563eb" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
