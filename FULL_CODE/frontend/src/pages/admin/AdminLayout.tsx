import { useState, type FormEvent } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Boxes,
  History,
  LayoutDashboard,
  Lock,
  LogOut,
  MessageSquare,
  MessageSquareWarning,
  Package,
  PlusCircle,
  Settings,
  ShieldCheck,
} from "lucide-react";
import { ApiError, api } from "@/api/client";
import { useUIStore } from "@/store/useUIStore";

const ADMIN_NAV = [
  { to: "/admin", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/admin/feedback", label: "Feedback", icon: MessageSquareWarning },
  { to: "/admin/catalogue", label: "Catalogue", icon: Package },
  { to: "/admin/products/new", label: "Add Product", icon: PlusCircle },
  { to: "/admin/inventory", label: "Inventory", icon: Boxes },
  { to: "/admin/audit", label: "Audit History", icon: History },
  { to: "/admin/settings", label: "Sandbox & Index", icon: Settings },
];

export default function AdminLayout() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { setAdminToken, setCatalogueMode, setActiveConversationId, catalogueMode, showToast } = useUIStore();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const sessionQ = useQuery({
    queryKey: ["admin-session"],
    queryFn: ({ signal }) => api.admin.getSession(signal),
    retry: false,
  });

  const loginMut = useMutation({
    mutationFn: () => api.admin.login({ username: username.trim(), password }),
    onSuccess: (res) => {
      setAuthError(null);
      setPassword("");
      if (res.session_token) {
        setAdminToken(res.session_token);
      }
      void qc.invalidateQueries({ queryKey: ["admin-session"] });
      void qc.invalidateQueries({ queryKey: ["mode-status"] });
      showToast(`Signed in as ${res.username ?? "admin"}`, "success");
    },
    onError: (err) => {
      if (err instanceof ApiError) {
        setAuthError(err.message);
      } else {
        setAuthError(err instanceof Error ? err.message : "Login failed.");
      }
    },
  });

  const logoutMut = useMutation({
    mutationFn: () => api.admin.logout(),
    onSuccess: () => {
      setAdminToken(null);
      qc.removeQueries({ queryKey: ["admin-dashboard"] });
      qc.removeQueries({ queryKey: ["admin-products"] });
      qc.removeQueries({ queryKey: ["admin-audit"] });
      void qc.invalidateQueries({ queryKey: ["admin-session"] });
      showToast("Signed out of Admin Portal", "info");
    },
  });

  const handleOpenSandboxAssistant = () => {
    setCatalogueMode("sandbox");
    setActiveConversationId(null);
    qc.clear();
    navigate("/assistant");
    showToast("Switched Assistant to Sandbox Catalogue", "info");
  };

  const session = sessionQ.data;

  if (sessionQ.isLoading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-16 text-sm text-[var(--text-secondary)]">
        Checking admin authorization…
      </div>
    );
  }

  if (sessionQ.isError) {
    return (
      <div className="mx-auto max-w-xl px-4 py-16">
        <div className="rounded-2xl border border-[var(--danger)]/35 bg-[var(--danger-bg)] p-6 text-sm text-[var(--danger)]">
          Admin backend unreachable. Ensure the FastAPI server is running.
        </div>
      </div>
    );
  }

  if (!session?.authenticated) {
    return (
      <div className="mx-auto max-w-md px-4 py-14">
        <div className="rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-6 shadow-[var(--shadow-subtle)] space-y-5">
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--accent)]">
              <Lock className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h1 className="font-display text-lg font-bold text-[var(--text-primary)]">
                Admin Portal Sign In
              </h1>
              <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
                Edits operate strictly on the isolated Sandbox Catalogue. Official competition files remain immutable.
              </p>
            </div>
          </div>

          {!session?.configured && (
            <div className="rounded-xl border border-[var(--warning)]/35 bg-[var(--warning-bg)] p-3.5 text-xs text-[var(--warning)] space-y-1">
              <p className="font-semibold">Admin credentials not yet configured on server</p>
              <p className="font-mono-code text-[11px]">
                Run: FULL_CODE/.venv/bin/python FULL_CODE/scripts/configure_admin.py
              </p>
            </div>
          )}

          {authError && (
            <div
              role="alert"
              className="rounded-xl border border-[var(--danger)]/35 bg-[var(--danger-bg)] p-3 text-xs text-[var(--danger)]"
            >
              {authError}
            </div>
          )}

          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              loginMut.mutate();
            }}
            className="space-y-4"
          >
            <div className="space-y-1.5">
              <label htmlFor="admin-username" className="block text-xs font-medium text-[var(--text-secondary)]">
                Administrator Username
              </label>
              <input
                id="admin-username"
                type="text"
                required
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="admin"
                className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3.5 py-2 text-sm text-[var(--text-primary)] focus:border-[var(--accent)] focus:outline-none"
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="admin-password" className="block text-xs font-medium text-[var(--text-secondary)]">
                Password
              </label>
              <input
                id="admin-password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] px-3.5 py-2 text-sm text-[var(--text-primary)] focus:border-[var(--accent)] focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={loginMut.isPending}
              className="rc-pressable w-full rounded-xl bg-[var(--accent)] px-4 py-2.5 text-sm font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
            >
              {loginMut.isPending ? "Signing in…" : "Sign in to Admin Portal"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 space-y-6">
      {/* Sandbox Isolation Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] px-4 py-3 shadow-[var(--shadow-subtle)]">
        <div className="flex flex-wrap items-center gap-2.5 text-xs">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--verified)]/30 bg-[var(--verified-bg)] px-2.5 py-1 font-medium text-[var(--verified)]">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Official Dataset Protected
          </span>
          <span className="text-[var(--text-secondary)]">
            Editing isolated <strong className="text-[var(--text-primary)]">Sandbox Catalogue</strong> (rev{" "}
            {session.sandbox_revision} · Signed in as{" "}
            <span className="font-mono-code text-[var(--text-primary)]">{session.username}</span>)
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleOpenSandboxAssistant}
            className="rc-pressable inline-flex items-center gap-1.5 rounded-lg border border-[var(--accent)]/40 bg-[var(--accent-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--accent)] hover:opacity-90"
          >
            <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
            {catalogueMode === "sandbox" ? "Test in Sandbox Assistant" : "Switch & Test in Sandbox Assistant"}
          </button>

          <button
            type="button"
            onClick={() => logoutMut.mutate()}
            disabled={logoutMut.isPending}
            className="rc-pressable inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            Sign Out
          </button>
        </div>
      </div>

      {/* Responsive Admin Sub-Navigation */}
      <nav className="flex flex-wrap items-center gap-1.5 border-b border-[var(--border)] pb-3" aria-label="Admin sections">
        {ADMIN_NAV.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium transition-colors ${
                  isActive
                    ? "bg-[var(--accent)] text-white"
                    : "border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`
              }
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              {item.label}
            </NavLink>
          );
        })}
      </nav>

      <Outlet />
    </div>
  );
}
