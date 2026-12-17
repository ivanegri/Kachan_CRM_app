"use client";

import React, { useEffect, useState } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { WhatsAppBubblePreview } from "@/components/templates/whatsapp-bubble-preview";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import { formatDateTimeBR } from "@/lib/utils";
import { WhatsAppTemplate } from "@/types/crm";

export const dynamic = "force-dynamic";

export default function TemplatesPage() {
  const [templates, setTemplates] = useState<WhatsAppTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadTemplates() {
    setLoading(true);
    try {
      const res = await apiFetch<{ items: WhatsAppTemplate[] }>("/templates");
      setTemplates(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar templates.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTemplates();
  }, []);

  async function handleSync() {
    setSyncing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<{ synced_count: number; dry_run_fallback: boolean; items: WhatsAppTemplate[] }>(
        "/templates/sync",
        { method: "POST" }
      );
      setTemplates(res.items);
      setNotice(
        res.dry_run_fallback
          ? `${res.synced_count} templates sincronizados em modo DRY_RUN (hello_world + exemplos do gabinete).`
          : `${res.synced_count} templates sincronizados com a Meta Graph API.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao sincronizar templates.");
    } finally {
      setSyncing(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Templates WhatsApp</h1>
            <p className="text-sm text-slate-500">
              Categoria real atribuída pela Meta (MARKETING vs. UTILITY) e pré-visualização oficial
            </p>
          </div>
          <Button onClick={handleSync} disabled={syncing}>
            <RefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Sincronizando..." : "Sincronizar Templates"}
          </Button>
        </div>

        {notice && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
            {notice}
          </div>
        )}
        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {loading ? (
          <p className="text-sm text-slate-500">Carregando templates...</p>
        ) : templates.length === 0 ? (
          <Card>
            <CardContent className="py-10 text-center text-sm text-slate-500">
              Nenhum template sincronizado ainda. Clique em <strong>Sincronizar Templates</strong> acima.
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-6 md:grid-cols-2">
            {templates.map((tpl) => {
              const isMarketing = tpl.category_meta === "MARKETING";
              return (
                <Card key={tpl.id}>
                  <CardHeader>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <CardTitle className="font-mono text-base">{tpl.name}</CardTitle>
                        <CardDescription className="mt-1">
                          Idioma: {tpl.language} • Sincronizado: {formatDateTimeBR(tpl.last_synced_at)}
                        </CardDescription>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge variant={tpl.status === "APPROVED" ? "success" : "warning"}>
                          {tpl.status}
                        </Badge>
                        <Badge variant={isMarketing ? "warning" : "default"}>
                          {tpl.category_meta}
                        </Badge>
                      </div>
                    </div>

                    {isMarketing && (
                      <div className="mt-2 flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
                        <span>
                          Atenção: a Meta classificou este template como <strong>MARKETING</strong> (custo mais alto por conversa que UTILITY).
                        </span>
                      </div>
                    )}
                  </CardHeader>
                  <CardContent>
                    <WhatsAppBubblePreview name={tpl.name} components={tpl.components || []} />
                  </CardContent>
                </Card>
              );
            })}
          </div>
        )}
      </div>
    </AppShell>
  );
}
