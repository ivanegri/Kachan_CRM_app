"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Eye, Pause, Play, Plus, XCircle } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { formatDateTimeBR } from "@/lib/utils";
import { Campaign } from "@/types/crm";

export const dynamic = "force-dynamic";

const CAMPAIGN_STATUS: Record<
  Campaign["status"],
  { label: string; variant: "default" | "success" | "warning" | "destructive" | "secondary" }
> = {
  draft: { label: "Rascunho", variant: "secondary" },
  scheduled: { label: "Agendada", variant: "default" },
  running: { label: "Em execução", variant: "warning" },
  paused: { label: "Pausada", variant: "secondary" },
  completed: { label: "Concluída", variant: "success" },
  cancelled: { label: "Cancelada", variant: "destructive" },
};

export default function CampanhasPage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [loading, setLoading] = useState(true);
  const [role, setRole] = useState<"admin" | "operator">("admin");
  const [error, setError] = useState<string | null>(null);

  async function loadCampaigns() {
    setLoading(true);
    try {
      const res = await apiFetch<{ items: Campaign[] }>("/campaigns");
      setCampaigns(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar campanhas.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadCampaigns();
    apiFetch<{ role: "admin" | "operator" }>("/me")
      .then((me) => setRole(me.role))
      .catch(() => {});
  }, []);

  async function handleAction(id: string, action: "start" | "pause" | "cancel") {
    try {
      await apiFetch(`/campaigns/${id}/${action}`, { method: "POST" });
      await loadCampaigns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao atualizar campanha.");
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Campanhas & Cadência</h1>
            <p className="text-sm text-slate-500">
              Disparos segmentados com controle de lotes, limite diário e proteção contra opt-out
            </p>
          </div>
          <Link href="/campanhas/nova">
            <Button>
              <Plus className="h-4 w-4" /> Nova Campanha
            </Button>
          </Link>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Campanha</th>
                  <th className="px-4 py-3">Template</th>
                  <th className="px-4 py-3">Cadência</th>
                  <th className="px-4 py-3">Progresso</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Criada em</th>
                  <th className="px-4 py-3 text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {loading ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                      Carregando campanhas...
                    </td>
                  </tr>
                ) : campaigns.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                      Nenhuma campanha criada ainda.
                    </td>
                  </tr>
                ) : (
                  campaigns.map((c) => {
                    const st = CAMPAIGN_STATUS[c.status] || CAMPAIGN_STATUS.draft;
                    return (
                      <tr key={c.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3 font-medium text-slate-900">
                          <Link href={`/campanhas/${c.id}`} className="hover:underline">
                            {c.name}
                          </Link>
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-mono text-xs text-slate-700">{c.template_name}</div>
                          <Badge
                            variant={c.category_meta === "MARKETING" ? "warning" : "secondary"}
                            className="mt-1"
                          >
                            {c.category_meta}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-600">
                          {c.batch_size}/lote • a cada {c.interval_minutes}min
                          <div>Teto diário: {c.daily_limit.toLocaleString("pt-BR")}</div>
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-700">
                          <div>Alvo: <strong>{c.total_targeted}</strong></div>
                          <div className="text-slate-500">
                            Env: {c.sent_count ?? 0} | Ent: {c.delivered_count ?? 0} | Lido: {c.read_count ?? 0}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <Badge variant={st.variant}>{st.label}</Badge>
                        </td>
                        <td className="px-4 py-3 text-xs text-slate-500">
                          {formatDateTimeBR(c.created_at)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1">
                            <Link href={`/campanhas/${c.id}`}>
                              <Button variant="ghost" size="sm" title="Detalhes">
                                <Eye className="h-4 w-4" />
                              </Button>
                            </Link>
                            {role === "admin" && ["draft", "paused", "scheduled"].includes(c.status) && (
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Iniciar"
                                onClick={() => handleAction(c.id, "start")}
                              >
                                <Play className="h-4 w-4 text-emerald-600" />
                              </Button>
                            )}
                            {role === "admin" && ["running", "scheduled"].includes(c.status) && (
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Pausar"
                                onClick={() => handleAction(c.id, "pause")}
                              >
                                <Pause className="h-4 w-4 text-amber-600" />
                              </Button>
                            )}
                            {role === "admin" && !["completed", "cancelled"].includes(c.status) && (
                              <Button
                                variant="ghost"
                                size="sm"
                                title="Cancelar"
                                onClick={() => handleAction(c.id, "cancel")}
                              >
                                <XCircle className="h-4 w-4 text-red-600" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </AppShell>
  );
}
