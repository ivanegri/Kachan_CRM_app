"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  BarChart3,
  FileSpreadsheet,
  LayoutTemplate,
  LogOut,
  MessageSquare,
  Send,
  Settings,
  ShieldAlert,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch } from "@/lib/api";
import { createClient } from "@/lib/supabase/client";
import { Badge } from "@/components/ui/badge";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard", icon: BarChart3 },
  { href: "/contatos", label: "Contatos", icon: Users },
  { href: "/importar", label: "Importação", icon: FileSpreadsheet },
  { href: "/templates", label: "Templates", icon: LayoutTemplate },
  { href: "/campanhas", label: "Campanhas", icon: Send },
  { href: "/configuracoes", label: "Configurações", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [role, setRole] = useState<"admin" | "operator">("admin");
  const [dryRun, setDryRun] = useState<boolean>(true);
  const [userEmail, setUserEmail] = useState<string>("gabinete@jundiai.sp.gov.br");

  useEffect(() => {
    let active = true;
    apiFetch<{ id: string | null; role: "admin" | "operator"; email: string | null }>("/me")
      .then((me) => {
        if (!active) return;
        setRole(me.role);
        if (me.email) setUserEmail(me.email);
      })
      .catch(() => {});

    apiFetch<{ dry_run_mode: boolean }>("/health")
      .then((h) => {
        if (active) setDryRun(h.dry_run_mode);
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, [pathname]);

  async function handleSignOut() {
    try {
      const supabase = createClient();
      await supabase.auth.signOut();
    } catch {
      // ignore em modo local
    }
    router.push("/login");
    router.refresh();
  }

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="hidden w-64 shrink-0 flex-col border-r bg-white md:flex">
        <div className="flex items-center gap-2.5 border-b px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-white">
            <MessageSquare className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold text-slate-900">CRM Kachan</p>
            <p className="text-xs text-slate-500">WhatsApp</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-primary/10 text-primary"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                )}
              >
                <Icon className="h-4 w-4" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="border-t p-4 space-y-3">
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-500">Perfil</span>
              <Badge variant={role === "admin" ? "default" : "secondary"}>
                {role === "admin" ? "Admin" : "Assessor"}
              </Badge>
            </div>
            <p className="mt-1 truncate text-xs text-slate-700">{userEmail}</p>
          </div>
          <button
            type="button"
            onClick={handleSignOut}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            <LogOut className="h-4 w-4" />
            Sair do sistema
          </button>
        </div>
      </aside>

      <div className="flex flex-1 flex-col min-w-0">
        {dryRun && (
          <div className="flex items-center justify-center gap-2 border-b border-amber-200 bg-amber-50 px-4 py-1.5 text-xs font-medium text-amber-900">
            <ShieldAlert className="h-3.5 w-3.5 text-amber-700" />
            <span>
              <strong>MODO HOMOLOGAÇÃO (DRY_RUN_MODE=true):</strong> Disparos percorrem toda a fila e geram IDs simulados sem custo na Meta.
            </span>
          </div>
        )}

        {/* Nav mobile */}
        <header className="flex items-center gap-2 overflow-x-auto border-b bg-white px-4 py-2.5 md:hidden">
          {NAV_ITEMS.map((item) => {
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium",
                  active ? "bg-primary text-white" : "bg-slate-100 text-slate-700"
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
