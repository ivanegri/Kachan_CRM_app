"use client";

import React, { useEffect, useState } from "react";
import { Save, Shield } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, Textarea } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";

export const dynamic = "force-dynamic";

interface SettingsData {
  current_tier_limit: number;
  quality_rating: "GREEN" | "YELLOW" | "RED";
  auto_reply_enabled: boolean;
  auto_reply_text: string;
  dry_run_mode: boolean;
  meta_configured: boolean;
  current_user_role: "admin" | "operator";
}

interface ProfileUser {
  id: string;
  full_name: string;
  role: "admin" | "operator";
  created_at: string;
}

export default function ConfiguracoesPage() {
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [users, setUsers] = useState<ProfileUser[]>([]);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<SettingsData>("/settings")
      .then((data) => {
        setSettings(data);
        if (data.current_user_role === "admin") {
          apiFetch<{ items: ProfileUser[] }>("/users")
            .then((u) => setUsers(u.items))
            .catch(() => {});
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Erro ao carregar configurações."));
  }, []);

  const isAdmin = settings?.current_user_role === "admin";

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!settings || !isAdmin) return;
    setSaving(true);
    setNotice(null);
    setError(null);
    try {
      await apiFetch("/settings", {
        method: "PATCH",
        body: JSON.stringify({
          current_tier_limit: Number(settings.current_tier_limit),
          quality_rating: settings.quality_rating,
          auto_reply_enabled: settings.auto_reply_enabled,
          auto_reply_text: settings.auto_reply_text,
        }),
      });
      setNotice("Configurações atualizadas com sucesso.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar.");
    } finally {
      setSaving(false);
    }
  }

  async function handleRoleChange(userId: string, role: "admin" | "operator") {
    try {
      await apiFetch(`/users/${userId}/role`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      });
      setUsers((prev) => prev.map((u) => (u.id === userId ? { ...u, role } : u)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao atualizar papel.");
    }
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Configurações do Gabinete & Meta</h1>
          <p className="text-sm text-slate-500">
            Regras de warm-up, resposta automática de triagem e controle de acesso (RBAC)
          </p>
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

        {settings && (
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle>Warm-up & Resposta Automática (Triagem)</CardTitle>
                  <CardDescription>
                    Apenas administradores podem alterar limites de tier e resposta automática
                  </CardDescription>
                </div>
                <div className="flex gap-2">
                  <Badge variant={settings.dry_run_mode ? "warning" : "success"}>
                    {settings.dry_run_mode ? "DRY_RUN_MODE=true" : "PRODUÇÃO ATIVA"}
                  </Badge>
                  <Badge variant={settings.meta_configured ? "success" : "secondary"}>
                    {settings.meta_configured ? "Credenciais Meta OK" : "Credenciais Meta Pendentes"}
                  </Badge>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSave} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">
                      Tier Diário da Meta (Warm-up)
                    </label>
                    <Select
                      disabled={!isAdmin}
                      value={settings.current_tier_limit}
                      onChange={(e) =>
                        setSettings({ ...settings, current_tier_limit: Number(e.target.value) })
                      }
                    >
                      <option value={250}>Tier 0 — 250 conversas/dia</option>
                      <option value={1000}>Tier 1 — 1.000 conversas/dia</option>
                      <option value={10000}>Tier 2 — 10.000 conversas/dia</option>
                      <option value={100000}>Tier 3 — 100.000 conversas/dia</option>
                    </Select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-700">Quality Rating</label>
                    <Select
                      disabled={!isAdmin}
                      value={settings.quality_rating}
                      onChange={(e) =>
                        setSettings({
                          ...settings,
                          quality_rating: e.target.value as "GREEN" | "YELLOW" | "RED",
                        })
                      }
                    >
                      <option value="GREEN">GREEN (Saudável)</option>
                      <option value="YELLOW">YELLOW (Atenção)</option>
                      <option value="RED">RED (Crítico)</option>
                    </Select>
                  </div>
                </div>

                <div className="flex items-center gap-2 pt-2">
                  <input
                    id="auto_reply"
                    type="checkbox"
                    disabled={!isAdmin}
                    className="h-4 w-4 rounded border-slate-300"
                    checked={settings.auto_reply_enabled}
                    onChange={(e) =>
                      setSettings({ ...settings, auto_reply_enabled: e.target.checked })
                    }
                  />
                  <label htmlFor="auto_reply" className="text-sm font-medium text-slate-700">
                    Enviar resposta automática de triagem quando cidadão responder (máx. 1x/24h)
                  </label>
                </div>

                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Texto da Resposta Automática
                  </label>
                  <Textarea
                    disabled={!isAdmin}
                    value={settings.auto_reply_text}
                    onChange={(e) => setSettings({ ...settings, auto_reply_text: e.target.value })}
                  />
                </div>

                {isAdmin && (
                  <Button type="submit" disabled={saving}>
                    <Save className="h-4 w-4" />
                    {saving ? "Salvando..." : "Salvar Configurações"}
                  </Button>
                )}
              </form>
            </CardContent>
          </Card>
        )}

        {isAdmin && (
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Shield className="h-4 w-4 text-primary" />
                Usuários e Papéis (RBAC)
              </CardTitle>
              <CardDescription>Gerencie permissões entre Admin e Assessor (Operator)</CardDescription>
            </CardHeader>
            <CardContent>
              {users.length === 0 ? (
                <p className="text-sm text-slate-500">
                  Nenhum perfil cadastrado ainda em <code>profiles</code>.
                </p>
              ) : (
                <div className="divide-y">
                  {users.map((u) => (
                    <div key={u.id} className="flex items-center justify-between py-3">
                      <div>
                        <p className="text-sm font-medium text-slate-900">{u.full_name}</p>
                        <p className="text-xs font-mono text-slate-400">{u.id}</p>
                      </div>
                      <Select
                        className="w-40"
                        value={u.role}
                        onChange={(e) =>
                          handleRoleChange(u.id, e.target.value as "admin" | "operator")
                        }
                      >
                        <option value="admin">Admin</option>
                        <option value="operator">Assessor</option>
                      </Select>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>
    </AppShell>
  );
}
