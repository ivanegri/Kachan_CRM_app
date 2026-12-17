"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, History, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Input, Select, Textarea } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { formatDateTimeBR, formatPhoneBR } from "@/lib/utils";
import { Contact, ContactInteraction, ContactStatus } from "@/types/crm";

export const dynamic = "force-dynamic";

interface ContactsListResponse {
  items: Contact[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

interface FilterOptions {
  bairros: string[];
  regioes: string[];
  liderancas: string[];
  tags: string[];
}

const STATUS_LABELS: Record<ContactStatus, { label: string; variant: "success" | "warning" | "destructive" | "secondary" }> = {
  active: { label: "Ativo", variant: "success" },
  opted_out: { label: "Opt-out", variant: "warning" },
  invalid_number: { label: "Inválido", variant: "destructive" },
  blocked: { label: "Bloqueado", variant: "secondary" },
};

export default function ContatosPage() {
  const [data, setData] = useState<ContactsListResponse | null>(null);
  const [options, setOptions] = useState<FilterOptions>({ bairros: [], regioes: [], liderancas: [], tags: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [userRole, setUserRole] = useState<"admin" | "operator">("admin");

  // Filtros server-side
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [bairro, setBairro] = useState("");
  const [regiao, setRegiao] = useState("");
  const [lideranca, setLideranca] = useState("");
  const [tag, setTag] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // Modal de edição/criação
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Contact | null>(null);
  const [formPhone, setFormPhone] = useState("");
  const [formName, setFormName] = useState("");
  const [formBairro, setFormBairro] = useState("");
  const [formRegiao, setFormRegiao] = useState("");
  const [formLideranca, setFormLideranca] = useState("");
  const [formTags, setFormTags] = useState("");
  const [formStatus, setFormStatus] = useState<ContactStatus>("active");
  const [formSource, setFormSource] = useState("");
  const [formNotes, setFormNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [interactions, setInteractions] = useState<ContactInteraction[]>([]);

  const loadContacts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams();
      params.set("page", String(page));
      params.set("page_size", "50");
      if (search.trim()) params.set("search", search.trim());
      if (statusFilter) params.set("status", statusFilter);
      if (bairro) params.append("bairros", bairro);
      if (regiao) params.append("regioes", regiao);
      if (lideranca) params.append("liderancas", lideranca);
      if (tag) params.append("tags", tag);

      const res = await apiFetch<ContactsListResponse>(`/contacts?${params.toString()}`);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar contatos.");
    } finally {
      setLoading(false);
    }
  }, [page, search, statusFilter, bairro, regiao, lideranca, tag]);

  useEffect(() => {
    loadContacts();
  }, [loadContacts]);

  useEffect(() => {
    apiFetch<FilterOptions>("/contacts/filter-options")
      .then(setOptions)
      .catch(() => {});
    apiFetch<{ role: "admin" | "operator" }>("/me")
      .then((me) => setUserRole(me.role))
      .catch(() => {});
  }, []);

  function openCreate() {
    setEditing(null);
    setFormPhone("");
    setFormName("");
    setFormBairro("");
    setFormRegiao("");
    setFormLideranca("");
    setFormTags("");
    setFormStatus("active");
    setFormSource("cadastro_manual");
    setFormNotes("");
    setInteractions([]);
    setModalOpen(true);
  }

  function openEdit(c: Contact) {
    setEditing(c);
    setFormPhone(c.phone_e164);
    setFormName(c.full_name || "");
    setFormBairro(c.bairro || "");
    setFormRegiao(c.regiao || "");
    setFormLideranca(c.lideranca || "");
    setFormTags((c.tags || []).join(", "));
    setFormStatus(c.status);
    setFormSource(c.opt_in_source || "");
    setFormNotes(c.notes || "");
    setModalOpen(true);
    apiFetch<{ items: ContactInteraction[] }>(`/contacts/${c.id}/interactions`)
      .then((r) => setInteractions(r.items))
      .catch(() => setInteractions([]));
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    const parsedTags = formTags
      .split(",")
      .map((t) => t.trim().toLowerCase())
      .filter(Boolean);

    try {
      if (editing) {
        await apiFetch(`/contacts/${editing.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            phone: formPhone,
            full_name: formName || null,
            bairro: formBairro || null,
            regiao: formRegiao || null,
            lideranca: formLideranca || null,
            tags: parsedTags,
            status: formStatus,
            opt_in_source: formSource || null,
            notes: formNotes || null,
          }),
        });
      } else {
        await apiFetch("/contacts", {
          method: "POST",
          body: JSON.stringify({
            phone: formPhone,
            full_name: formName || null,
            bairro: formBairro || null,
            regiao: formRegiao || null,
            lideranca: formLideranca || null,
            tags: parsedTags,
            status: formStatus,
            opt_in_source: formSource || null,
            notes: formNotes || null,
          }),
        });
      }
      setModalOpen(false);
      await loadContacts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar contato.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(c: Contact) {
    if (!confirm(`Excluir permanentemente ${c.full_name || c.phone_e164}?`)) return;
    try {
      await apiFetch(`/contacts/${c.id}`, { method: "DELETE" });
      await loadContacts();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao excluir.");
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Base de Contatos</h1>
            <p className="text-sm text-slate-500">
              Paginação server-side (50 por página) otimizada para 50.000+ cidadãos
            </p>
          </div>
          <Button onClick={openCreate}>
            <Plus className="h-4 w-4" />
            Novo Contato
          </Button>
        </div>

        {/* Filtros combinados */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-medium text-slate-700">
              Segmentação Territorial & Busca ({data?.total.toLocaleString("pt-BR") ?? 0} resultados exatos)
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div className="relative lg:col-span-2">
              <Search className="absolute left-3 top-3 h-4 w-4 text-slate-400" />
              <Input
                className="pl-9"
                placeholder="Buscar nome ou telefone..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </div>

            <Select
              value={regiao}
              onChange={(e) => {
                setRegiao(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Todas regiões</option>
              {options.regioes.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </Select>

            <Select
              value={bairro}
              onChange={(e) => {
                setBairro(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Todos bairros</option>
              {options.bairros.map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </Select>

            <Select
              value={tag}
              onChange={(e) => {
                setTag(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Todas tags</option>
              {options.tags.map((t) => (
                <option key={t} value={t}>
                  #{t}
                </option>
              ))}
            </Select>

            <Select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Todos status</option>
              <option value="active">Ativos</option>
              <option value="opted_out">Opt-out</option>
              <option value="invalid_number">Inválidos</option>
              <option value="blocked">Bloqueados</option>
            </Select>

            <Select
              value={lideranca}
              onChange={(e) => {
                setLideranca(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Todas lideranças</option>
              {options.liderancas.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </Select>
          </CardContent>
        </Card>

        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {error}
          </div>
        )}

        {/* Tabela */}
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b bg-slate-50 text-xs uppercase text-slate-500">
                <tr>
                  <th className="px-4 py-3">Nome</th>
                  <th className="px-4 py-3">WhatsApp (E.164)</th>
                  <th className="px-4 py-3">Bairro / Região</th>
                  <th className="px-4 py-3">Liderança</th>
                  <th className="px-4 py-3">Tags</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {loading ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                      Carregando contatos...
                    </td>
                  </tr>
                ) : !data?.items.length ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                      Nenhum contato encontrado para os filtros aplicados.
                    </td>
                  </tr>
                ) : (
                  data.items.map((c) => {
                    const st = STATUS_LABELS[c.status] || STATUS_LABELS.active;
                    return (
                      <tr key={c.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3 font-medium text-slate-900">
                          {c.full_name || "Sem nome"}
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-slate-700">
                          {formatPhoneBR(c.phone_e164)}
                        </td>
                        <td className="px-4 py-3 text-slate-600">
                          <div>{c.bairro || "—"}</div>
                          <div className="text-xs text-slate-400">{c.regiao || ""}</div>
                        </td>
                        <td className="px-4 py-3 text-slate-600">{c.lideranca || "—"}</td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-1">
                            {(c.tags || []).map((t) => (
                              <Badge key={t} variant="secondary">
                                {t}
                              </Badge>
                            ))}
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          <Badge variant={st.variant}>{st.label}</Badge>
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1">
                            <Button variant="ghost" size="sm" onClick={() => openEdit(c)}>
                              <Pencil className="h-3.5 w-3.5" />
                            </Button>
                            {userRole === "admin" && (
                              <Button variant="ghost" size="sm" onClick={() => handleDelete(c)}>
                                <Trash2 className="h-3.5 w-3.5 text-red-600" />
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

          {/* Paginação */}
          {data && (
            <div className="flex items-center justify-between border-t px-4 py-3 text-sm text-slate-600">
              <span>
                Página <strong>{data.page}</strong> de <strong>{data.total_pages}</strong> (
                {data.total.toLocaleString("pt-BR")} contatos)
              </span>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="h-4 w-4" /> Anterior
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= data.total_pages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Próxima <ChevronRight className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}
        </Card>
      </div>

      {/* Modal Criar / Editar + Histórico */}
      <Dialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editing ? "Editar Contato" : "Novo Contato"}
        description="Telefones são normalizados automaticamente para E.164 (55 + DDD + 9 + 8 dígitos)"
      >
        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Telefone / WhatsApp *</label>
              <Input
                required
                placeholder="(11) 99999-8888"
                value={formPhone}
                onChange={(e) => setFormPhone(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Nome Completo</label>
              <Input
                placeholder="Maria da Silva"
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Bairro</label>
              <Input
                placeholder="Eloy Chaves"
                value={formBairro}
                onChange={(e) => setFormBairro(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Região</label>
              <Input
                placeholder="Vetor Oeste"
                value={formRegiao}
                onChange={(e) => setFormRegiao(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Liderança / Núcleo</label>
              <Input
                placeholder="Associação de Bairro"
                value={formLideranca}
                onChange={(e) => setFormLideranca(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Status</label>
              <Select
                value={formStatus}
                onChange={(e) => setFormStatus(e.target.value as ContactStatus)}
              >
                <option value="active">Ativo</option>
                <option value="opted_out">Opt-out</option>
                <option value="invalid_number">Número Inválido</option>
                <option value="blocked">Bloqueado</option>
              </Select>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Tags (separadas por vírgula)</label>
              <Input
                placeholder="saude, esporte, evento_2026"
                value={formTags}
                onChange={(e) => setFormTags(e.target.value)}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Origem do Opt-in</label>
              <Input
                placeholder="planilha_gabinete"
                value={formSource}
                onChange={(e) => setFormSource(e.target.value)}
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Observações</label>
            <Textarea
              placeholder="Anotações do atendimento..."
              value={formNotes}
              onChange={(e) => setFormNotes(e.target.value)}
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Salvando..." : "Salvar Contato"}
            </Button>
          </div>
        </form>

        {editing && (
          <div className="mt-6 border-t pt-4">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-800">
              <History className="h-4 w-4" /> Histórico de Interações ({interactions.length})
            </h3>
            {interactions.length === 0 ? (
              <p className="text-xs text-slate-500">Nenhuma interação registrada para este contato.</p>
            ) : (
              <div className="max-h-48 space-y-2 overflow-y-auto pr-1">
                {interactions.map((item) => (
                  <div key={item.id} className="rounded-lg border bg-slate-50 p-2.5 text-xs">
                    <div className="flex items-center justify-between text-slate-500">
                      <span className="font-semibold text-slate-700">
                        {item.direction === "inbound" ? "Recebida" : "Enviada"} • {item.interaction_type}
                      </span>
                      <span>{formatDateTimeBR(item.created_at)}</span>
                    </div>
                    {item.content && <p className="mt-1 text-slate-800">{item.content}</p>}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Dialog>
    </AppShell>
  );
}
