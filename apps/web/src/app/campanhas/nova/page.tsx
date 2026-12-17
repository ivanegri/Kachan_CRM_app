"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, Send, Users } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { WhatsAppBubblePreview } from "@/components/templates/whatsapp-bubble-preview";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { WhatsAppTemplate } from "@/types/crm";

export const dynamic = "force-dynamic";

interface FilterOptions {
  bairros: string[];
  regioes: string[];
  liderancas: string[];
  tags: string[];
}

interface SegmentPreviewRes {
  eligible_count: number;
  category_meta: string;
  estimated_unit_cost_brl: number;
  estimated_total_brl: number;
}

export default function NovaCampanhaPage() {
  const router = useRouter();
  const [templates, setTemplates] = useState<WhatsAppTemplate[]>([]);
  const [options, setOptions] = useState<FilterOptions>({ bairros: [], regioes: [], liderancas: [], tags: [] });
  const [role, setRole] = useState<"admin" | "operator">("admin");
  const [tierLimit, setTierLimit] = useState(250);

  const [name, setName] = useState("");
  const [templateId, setTemplateId] = useState("");
  const [selectedBairro, setSelectedBairro] = useState("");
  const [selectedRegiao, setSelectedRegiao] = useState("");
  const [selectedTag, setSelectedTag] = useState("");
  const [batchSize, setBatchSize] = useState(250);
  const [intervalMinutes, setIntervalMinutes] = useState(30);
  const [dailyLimit, setDailyLimit] = useState(250);
  const [scheduledAt, setScheduledAt] = useState("");
  const [startImmediately, setStartImmediately] = useState(false);

  const [preview, setPreview] = useState<SegmentPreviewRes | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedTemplate = templates.find((t) => t.id === templateId);

  useEffect(() => {
    apiFetch<{ items: WhatsAppTemplate[] }>("/templates")
      .then((res) => {
        const approved = res.items.filter((t) => t.status === "APPROVED");
        setTemplates(approved);
        if (approved.length > 0) setTemplateId(approved[0].id);
      })
      .catch(() => {});

    apiFetch<FilterOptions>("/contacts/filter-options")
      .then(setOptions)
      .catch(() => {});

    apiFetch<{ role: "admin" | "operator" }>("/me")
      .then((me) => setRole(me.role))
      .catch(() => {});

    apiFetch<{ current_tier_limit: number }>("/settings")
      .then((s) => {
        setTierLimit(s.current_tier_limit);
        setDailyLimit(s.current_tier_limit);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const seg = {
      bairros: selectedBairro ? [selectedBairro] : [],
      regioes: selectedRegiao ? [selectedRegiao] : [],
      liderancas: [],
      tags: selectedTag ? [selectedTag] : [],
    };
    apiFetch<SegmentPreviewRes>("/contacts/segment-preview", {
      method: "POST",
      body: JSON.stringify({
        segment_filter: seg,
        category_meta: selectedTemplate?.category_meta || "UTILITY",
      }),
    })
      .then(setPreview)
      .catch(() => {});
  }, [selectedBairro, selectedRegiao, selectedTag, selectedTemplate?.category_meta]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!templateId) {
      setError("Sincronize e selecione um template APPROVED primeiro.");
      return;
    }
    setSubmitting(true);
    setError(null);

    try {
      const created = await apiFetch<{ id: string }>("/campaigns", {
        method: "POST",
        body: JSON.stringify({
          name,
          template_id: templateId,
          segment_filter: {
            bairros: selectedBairro ? [selectedBairro] : [],
            regioes: selectedRegiao ? [selectedRegiao] : [],
            liderancas: [],
            tags: selectedTag ? [selectedTag] : [],
          },
          batch_size: Number(batchSize),
          interval_minutes: Number(intervalMinutes),
          daily_limit: Number(dailyLimit),
          scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
          start_immediately: role === "admin" ? startImmediately : false,
        }),
      });
      router.push(`/campanhas/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao criar campanha.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Nova Campanha</h1>
          <p className="text-sm text-slate-500">
            Wizard com estimativa de custo Meta, contagem de ativos elegíveis e cadência de warm-up
          </p>
        </div>

        <form onSubmit={handleSubmit} className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            {/* Passo 1: Nome & Template */}
            <Card>
              <CardHeader>
                <CardTitle>1. Identificação & Template Aprovado</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Nome da Campanha *</label>
                  <Input
                    required
                    placeholder="Ex: Convite Audiência Pública Saúde — Vetor Oeste"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Template WhatsApp *</label>
                  <Select value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
                    {templates.length === 0 && <option value="">Nenhum template APPROVED disponível</option>}
                    {templates.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({t.language}) — [{t.category_meta}]
                      </option>
                    ))}
                  </Select>
                </div>
              </CardContent>
            </Card>

            {/* Passo 2: Segmentação */}
            <Card>
              <CardHeader>
                <CardTitle>2. Segmentação (Apenas Contatos Ativos)</CardTitle>
                <CardDescription>
                  Contatos com status opted_out, invalid_number ou blocked são automaticamente excluídos
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Região</label>
                  <Select value={selectedRegiao} onChange={(e) => setSelectedRegiao(e.target.value)}>
                    <option value="">Todas regiões</option>
                    {options.regioes.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Bairro</label>
                  <Select value={selectedBairro} onChange={(e) => setSelectedBairro(e.target.value)}>
                    <option value="">Todos bairros</option>
                    {options.bairros.map((b) => (
                      <option key={b} value={b}>
                        {b}
                      </option>
                    ))}
                  </Select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Tag</label>
                  <Select value={selectedTag} onChange={(e) => setSelectedTag(e.target.value)}>
                    <option value="">Todas tags</option>
                    {options.tags.map((t) => (
                      <option key={t} value={t}>
                        #{t}
                      </option>
                    ))}
                  </Select>
                </div>
              </CardContent>
            </Card>

            {/* Passo 3: Cadência */}
            <Card>
              <CardHeader>
                <CardTitle>3. Controle de Cadência & Agendamento</CardTitle>
                <CardDescription>
                  Tier atual da conta: <strong>{tierLimit.toLocaleString("pt-BR")}</strong> envios/dia
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-3">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">Qtd. por Lote (batch_size)</label>
                    <Input
                      type="number"
                      min={1}
                      max={5000}
                      value={batchSize}
                      onChange={(e) => setBatchSize(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">Intervalo (minutos)</label>
                    <Input
                      type="number"
                      min={1}
                      max={1440}
                      value={intervalMinutes}
                      onChange={(e) => setIntervalMinutes(Number(e.target.value))}
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">Limite Diário</label>
                    <Input
                      type="number"
                      min={1}
                      max={100000}
                      value={dailyLimit}
                      onChange={(e) => setDailyLimit(Number(e.target.value))}
                    />
                  </div>
                </div>

                {role === "admin" ? (
                  <div className="grid gap-4 sm:grid-cols-2 pt-2 border-t">
                    <div>
                      <label className="mb-1 block text-xs font-medium text-slate-700">
                        Agendar para (opcional)
                      </label>
                      <Input
                        type="datetime-local"
                        disabled={startImmediately}
                        value={scheduledAt}
                        onChange={(e) => setScheduledAt(e.target.value)}
                      />
                    </div>
                    <div className="flex items-center gap-2 pt-5">
                      <input
                        id="start_now"
                        type="checkbox"
                        className="h-4 w-4 rounded border-slate-300"
                        checked={startImmediately}
                        onChange={(e) => setStartImmediately(e.target.checked)}
                      />
                      <label htmlFor="start_now" className="text-sm font-medium text-slate-700">
                        Iniciar disparo imediatamente após salvar
                      </label>
                    </div>
                  </div>
                ) : (
                  <div className="rounded-md bg-slate-100 p-3 text-xs text-slate-700">
                    Perfil <strong>Assessor</strong>: a campanha será salva como <strong>Rascunho</strong> para aprovação e disparo por um Administrador.
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Coluna Direita: Resumo + Preview */}
          <div className="space-y-6">
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Users className="h-4 w-4 text-primary" />
                  Alcance & Custo Estimado
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="rounded-lg bg-slate-50 p-4">
                  <p className="text-xs text-slate-500">Contatos Elegíveis (status = active)</p>
                  <p className="text-3xl font-bold text-slate-900">
                    {preview?.eligible_count.toLocaleString("pt-BR") ?? "—"}
                  </p>
                </div>

                <div className="flex items-center justify-between text-sm">
                  <span className="text-slate-600">Categoria Meta:</span>
                  <Badge variant={selectedTemplate?.category_meta === "MARKETING" ? "warning" : "default"}>
                    {selectedTemplate?.category_meta ?? "—"}
                  </Badge>
                </div>

                <div className="flex items-center justify-between text-sm">
                  <span className="text-slate-600">Estimativa de custo Meta:</span>
                  <span className="font-semibold text-slate-900">
                    R$ {preview?.estimated_total_brl.toFixed(2) ?? "0.00"}
                  </span>
                </div>

                {selectedTemplate?.category_meta === "MARKETING" && (
                  <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
                    <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
                    <span>Template MARKETING possui tarifa superior a UTILITY na Meta.</span>
                  </div>
                )}

                {error && (
                  <div className="rounded-md bg-red-50 p-3 text-xs text-red-700 border border-red-200">
                    {error}
                  </div>
                )}

                <Button type="submit" className="w-full" disabled={submitting || !templateId}>
                  <Send className="h-4 w-4" />
                  {submitting
                    ? "Criando campanha..."
                    : role === "admin" && startImmediately
                    ? "Criar e Iniciar Disparo"
                    : "Salvar Campanha"}
                </Button>
              </CardContent>
            </Card>

            {selectedTemplate && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-sm">Preview do Template</CardTitle>
                </CardHeader>
                <CardContent>
                  <WhatsAppBubblePreview
                    name={selectedTemplate.name}
                    components={selectedTemplate.components || []}
                  />
                </CardContent>
              </Card>
            )}
          </div>
        </form>
      </div>
    </AppShell>
  );
}
