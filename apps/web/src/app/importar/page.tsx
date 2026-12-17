"use client";

import React, { useState } from "react";
import { CheckCircle2, Download, FileSpreadsheet, UploadCloud } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { apiFetch, getApiBase } from "@/lib/api";

export const dynamic = "force-dynamic";

interface PreviewResponse {
  columns: string[];
  total_rows: number;
  suggested_mapping: Record<string, string | null>;
  sample_rows: Record<string, string>[];
}

interface ImportSummary {
  total_rows: number;
  valid_unique_rows: number;
  inserted: number;
  updated: number;
  opted_out_preserved: number;
  duplicates_in_file: number;
  invalid_count: number;
  error_report_id: string | null;
  sample_errors: { linha: number; telefone_bruto: string; nome: string; motivo: string }[];
}

const TARGET_FIELDS = [
  { key: "phone", label: "Telefone / WhatsApp *", required: true },
  { key: "full_name", label: "Nome Completo" },
  { key: "bairro", label: "Bairro" },
  { key: "regiao", label: "Região" },
  { key: "lideranca", label: "Liderança / Núcleo" },
  { key: "tags", label: "Tags" },
  { key: "opt_in_source", label: "Origem do Opt-in" },
  { key: "notes", label: "Observações" },
];

export default function ImportarPage() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [optInSource, setOptInSource] = useState("planilha_gabinete");
  const [defaultTags, setDefaultTags] = useState("");
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [importing, setImporting] = useState(false);
  const [summary, setSummary] = useState<ImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleFileSelect(selected: File | null) {
    setFile(selected);
    setSummary(null);
    setPreview(null);
    setError(null);
    if (!selected) return;

    setLoadingPreview(true);
    try {
      const form = new FormData();
      form.append("file", selected);
      const data = await apiFetch<PreviewResponse>("/contacts/import/preview", {
        method: "POST",
        body: form,
      });
      setPreview(data);
      const initialMap: Record<string, string> = {};
      for (const f of TARGET_FIELDS) {
        const sug = data.suggested_mapping[f.key];
        if (sug) initialMap[f.key] = sug;
      }
      setMapping(initialMap);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao inspecionar planilha.");
    } finally {
      setLoadingPreview(false);
    }
  }

  async function handleImport() {
    if (!file || !mapping.phone) {
      setError("Selecione um arquivo e mapeie a coluna obrigatória de Telefone.");
      return;
    }
    setImporting(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("mapping_json", JSON.stringify(mapping));
      if (optInSource) form.append("opt_in_source", optInSource);
      if (defaultTags) form.append("default_tags", defaultTags);

      const res = await apiFetch<ImportSummary>("/contacts/import", {
        method: "POST",
        body: form,
      });
      setSummary(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro na importação.");
    } finally {
      setImporting(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Importação e Higienização (50k)</h1>
          <p className="text-sm text-slate-500">
            Processamento em lote via FastAPI + Pandas: normaliza celulares E.164, descarta fixos e preserva opt-outs
          </p>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <FileSpreadsheet className="h-5 w-5 text-primary" />
              1. Selecionar Planilha (CSV ou XLSX)
            </CardTitle>
            <CardDescription>
              Suporta até 50.000+ linhas com upsert em lotes de 1.000 registros
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-8 text-center hover:border-primary hover:bg-primary/5 transition-colors">
              <UploadCloud className="mb-2 h-8 w-8 text-slate-400" />
              <span className="text-sm font-medium text-slate-700">
                {file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : "Clique para selecionar CSV ou XLSX"}
              </span>
              <input
                type="file"
                accept=".csv,.xlsx,.xls"
                className="hidden"
                onChange={(e) => handleFileSelect(e.target.files?.[0] || null)}
              />
            </label>
            {loadingPreview && <p className="text-sm text-slate-500">Lendo cabeçalhos da planilha...</p>}
          </CardContent>
        </Card>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        )}

        {preview && (
          <Card>
            <CardHeader>
              <CardTitle>2. Mapeamento Visual de Colunas ({preview.total_rows.toLocaleString("pt-BR")} linhas detectadas)</CardTitle>
              <CardDescription>Associe cada campo do CRM à coluna correspondente da sua planilha</CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {TARGET_FIELDS.map((field) => (
                  <div key={field.key}>
                    <label className="mb-1 block text-xs font-medium text-slate-700">{field.label}</label>
                    <Select
                      value={mapping[field.key] || ""}
                      onChange={(e) =>
                        setMapping((prev) => ({ ...prev, [field.key]: e.target.value }))
                      }
                    >
                      <option value="">— Ignorar —</option>
                      {preview.columns.map((col) => (
                        <option key={col} value={col}>
                          {col}
                        </option>
                      ))}
                    </Select>
                  </div>
                ))}
              </div>

              <div className="grid gap-4 sm:grid-cols-2 border-t pt-4">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Origem padrão (opt_in_source)</label>
                  <Input value={optInSource} onChange={(e) => setOptInSource(e.target.value)} />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">Tags padrão (separadas por vírgula)</label>
                  <Input
                    placeholder="ex: base_2026, evento_jundiai"
                    value={defaultTags}
                    onChange={(e) => setDefaultTags(e.target.value)}
                  />
                </div>
              </div>

              <div className="flex justify-end">
                <Button onClick={handleImport} disabled={importing || !mapping.phone}>
                  {importing ? "Higienizando e salvando..." : "Executar Importação"}
                </Button>
              </div>
            </CardContent>
          </Card>
        )}

        {summary && (
          <Card className="border-emerald-200">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-emerald-700">
                <CheckCircle2 className="h-5 w-5" />
                Resumo da Importação
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-5">
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Inseridos</p>
                  <p className="text-xl font-bold text-emerald-700">{summary.inserted.toLocaleString("pt-BR")}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Atualizados</p>
                  <p className="text-xl font-bold text-blue-700">{summary.updated.toLocaleString("pt-BR")}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Duplicados</p>
                  <p className="text-xl font-bold text-slate-700">{summary.duplicates_in_file.toLocaleString("pt-BR")}</p>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <p className="text-xs text-slate-500">Inválidos / Fixos</p>
                  <p className="text-xl font-bold text-red-700">{summary.invalid_count.toLocaleString("pt-BR")}</p>
                </div>
                <div className="rounded-lg bg-amber-50 p-3">
                  <p className="text-xs text-amber-800">Opt-outs Preservados</p>
                  <p className="text-xl font-bold text-amber-900">
                    {summary.opted_out_preserved.toLocaleString("pt-BR")}
                  </p>
                </div>
              </div>

              {summary.error_report_id && (
                <div className="flex items-center justify-between rounded-lg border bg-slate-50 p-3">
                  <div className="text-sm text-slate-700">
                    Relatório completo de linhas descartadas disponível em CSV.
                  </div>
                  <a
                    href={`${getApiBase()}/contacts/import/errors/${summary.error_report_id}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <Button variant="outline" size="sm">
                      <Download className="h-4 w-4" /> Baixar CSV de Erros
                    </Button>
                  </a>
                </div>
              )}

              {summary.sample_errors.length > 0 && (
                <div className="overflow-x-auto rounded-lg border">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-slate-500">
                      <tr>
                        <th className="px-3 py-2">Linha</th>
                        <th className="px-3 py-2">Telefone Bruto</th>
                        <th className="px-3 py-2">Nome</th>
                        <th className="px-3 py-2">Motivo</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {summary.sample_errors.map((e, i) => (
                        <tr key={i}>
                          <td className="px-3 py-2">{e.linha}</td>
                          <td className="px-3 py-2 font-mono">{e.telefone_bruto}</td>
                          <td className="px-3 py-2">{e.nome}</td>
                          <td className="px-3 py-2">
                            <Badge variant="destructive">{e.motivo}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </AppShell>
  );
}
