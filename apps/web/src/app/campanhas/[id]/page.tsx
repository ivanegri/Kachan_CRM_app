"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, ChevronLeft, ChevronRight, Pause, Play, RefreshCw, XCircle } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { formatDateTimeBR, formatPhoneBR } from "@/lib/utils";
import { Campaign } from "@/types/crm";

export const dynamic = "force-dynamic";

interface CampaignMessageRow {
  id: string;
  full_name: string | null;
  phone_e164: string;
  bairro: string | null;
  contact_status: string;
  meta_message_id: string | null;
  status: string;
  error_code: string | null;
  error_message: string | null;
  sent_at: string | null;
  delivered_at: string | null;
  read_at: string | null;
  replied_at: string | null;
}

interface MessagesResponse {
  items: CampaignMessageRow[];
  total: number;
  page: number;
  total_pages: number;
}

export default function CampanhaDetalhesPage() {
  const params = useParams<{ id: string }>();
  const campaignId = params.id;

  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [messages, setMessages] = useState<MessagesResponse | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [role, setRole] = useState<"admin" | "operator">("admin");
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const qs = new URLSearchParams({ page: String(page), page_size: "50" });
      if (statusFilter) qs.set("status", statusFilter);

      const [c, m] = await Promise.all([
        apiFetch<Campaign>(`/campaigns/${campaignId}`),
        apiFetch<MessagesResponse>(`/campaigns/${campaignId}/messages?${qs.toString()}`),
      ]);
      setCampaign(c);
      setMessages(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar campanha.");
    }
  }, [campaignId, page, statusFilter]);

  useEffect(() => {
    loadData();
    apiFetch<{ role: "admin" | "operator" }>("/me")
      .then((me) => setRole(me.role))
      .catch(() => {});
  }, [loadData]);

  async function runAction(action: "start" | "pause" | "cancel") {
    try {
      await apiFetch(`/campaigns/${campaignId}/${action}`, { method: "POST" });
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro na ação.");
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            <Link href="/campanhas">
              <Button variant="outline" size="sm">
                <ArrowLeft className="h-4 w-4" /> Voltar
              </Button>
            </Link>
            <div>
              <h1 className="text-xl font-bold text-slate-900">{campaign?.name || "Campanha"}</h1>
              <p className="text-xs text-slate-500">
                Template: <span className="font-mono">{campaign?.template_name}</span> • Status:{" "}
                <strong>{campaign?.status}</strong>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" size="sm" onClick={loadData}>
              <RefreshCw className="h-4 w-4" /> Atualizar
            </Button>
            {role === "admin" && campaign && ["draft", "paused", "scheduled"].includes(campaign.status) && (
              <Button size="sm" onClick={() => runAction("start")}>
                <Play className="h-4 w-4" /> Iniciar
              </Button>
            )}
            {role === "admin" && campaign && ["running", "scheduled"].includes(campaign.status) && (
              <Button variant="outline" size="sm" onClick={() => runAction("pause")}>
                <Pause className="h-4 w-4" /> Pausar
              </Button>
            )}
            {role === "admin" && campaign && !["completed", "cancelled"].includes(campaign.status) && (
              <Button variant="destructive" size="sm" onClick={() => runAction("cancel")}>
                <XCircle className="h-4 w-4" /> Cancelar
              </Button>
            )}
          </div>
        </div>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {/* Cards de funil */}
        <div className="grid gap-3 sm:grid-cols-6">
          {[
            { label: "Na Fila", val: campaign?.queued_count ?? 0 },
            { label: "Enviadas", val: campaign?.sent_count ?? 0 },
            { label: "Entregues", val: campaign?.delivered_count ?? 0 },
            { label: "Lidas", val: campaign?.read_count ?? 0 },
            { label: "Respondidas", val: campaign?.replied_count ?? 0 },
            { label: "Falhas", val: campaign?.failed_count ?? 0 },
          ].map((k) => (
            <Card key={k.label}>
              <CardHeader className="p-3 pb-1">
                <CardTitle className="text-xs text-slate-500">{k.label}</CardTitle>
              </CardHeader>
              <CardContent className="p-3 pt-0">
                <p className="text-xl font-bold">{k.val.toLocaleString("pt-BR")}</p>
              </CardContent>
            </Card>
          ))}
        </div>

        {/* Tabela de mensagens */}
        <Card>
          <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <CardTitle className="text-sm">Rastreamento Individual ({messages?.total ?? 0} mensagens)</CardTitle>
            <Select
              className="sm:w-48"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Todos status</option>
              <option value="queued">Na fila (queued)</option>
              <option value="sent">Enviado (sent)</option>
              <option value="delivered">Entregue (delivered)</option>
              <option value="read">Lido (read)</option>
              <option value="replied">Respondido (replied)</option>
              <option value="failed">Falha (failed)</option>
            </Select>
          </CardHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-y bg-slate-50 uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-2.5">Contato</th>
                  <th className="px-4 py-2.5">Telefone</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">WAMID</th>
                  <th className="px-4 py-2.5">Enviado / Entregue / Lido</th>
                  <th className="px-4 py-2.5">Erro</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {!messages?.items.length ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                      Nenhuma mensagem encontrada.
                    </td>
                  </tr>
                ) : (
                  messages.items.map((m) => (
                    <tr key={m.id}>
                      <td className="px-4 py-2.5 font-medium text-slate-900">
                        {m.full_name || "Sem nome"}
                        <div className="text-[11px] text-slate-400">{m.bairro || "—"}</div>
                      </td>
                      <td className="px-4 py-2.5 font-mono">{formatPhoneBR(m.phone_e164)}</td>
                      <td className="px-4 py-2.5">
                        <Badge
                          variant={
                            m.status === "failed"
                              ? "destructive"
                              : m.status === "read" || m.status === "replied"
                              ? "success"
                              : "default"
                          }
                        >
                          {m.status}
                        </Badge>
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 max-w-[180px] truncate">
                        {m.meta_message_id || "—"}
                      </td>
                      <td className="px-4 py-2.5 text-slate-600">
                        <div>Env: {formatDateTimeBR(m.sent_at)}</div>
                        <div>Ent: {formatDateTimeBR(m.delivered_at)} • Lido: {formatDateTimeBR(m.read_at)}</div>
                      </td>
                      <td className="px-4 py-2.5 text-red-600">
                        {m.error_code ? `${m.error_code}: ${m.error_message || ""}` : "—"}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          {messages && (
            <div className="flex items-center justify-between border-t px-4 py-3 text-xs text-slate-600">
              <span>
                Página {messages.page} de {messages.total_pages}
              </span>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= messages.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>
    </AppShell>
  );
}
