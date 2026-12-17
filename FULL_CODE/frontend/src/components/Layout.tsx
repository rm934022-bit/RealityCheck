import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { ChevronDown, Database, Menu, Moon, ShieldCheck, Sun, Wrench, X } from "lucide-react";
import { api } from "@/api/client";
import { ToastHost } from "@/components/ToastHost";
import { dropdownReveal, MOTION_EASE } from "@/lib/motion";
import { useUIStore } from "@/store/useUIStore";

const PRIMARY_NAV = [
  { to: "/", label: "Discover", end: true },
  { to: "/catalogue", label: "Catalogue" },
  { to: "/compare", label: "Compare" },
  { to: "/policies", label: "Store Policies" },
];

const DEVELOPER_NAV = [
  { to: "/admin", label: "Admin Portal", desc: "Manage sandbox catalogue, inventory & audit" },
  { to: "/evaluation", label: "EvalLab", desc: "Stored benchmarks & regression metrics" },
  { to: "/verification", label: "FactGate Lab", desc: "Live claim verification & PriceGuard" },
  { to: "/system", label: "System Status", desc: "SQLite, FAISS worker & offline health" },
];

export function Layout() {
  const qc = useQueryClient();
  const { theme, toggleTheme, compareIds, catalogueMode, setCatalogueMode, showToast } = useUIStore();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [devMenuOpen, setDevMenuOpen] = useState(false);
  const devMenuRef = useRef<HTMLDivElement | null>(null);
  const location = useLocation();

  const isDevRoute = DEVELOPER_NAV.some((d) => location.pathname.startsWith(d.to));
  const modeQ = useQuery({
    queryKey: ["mode-status", catalogueMode],
    queryFn: ({ signal }) => api.getModeStatus(signal),
    retry: false,
  });

  const handleToggleMode = () => {
    const next = catalogueMode === "official" ? "sandbox" : "official";
    setCatalogueMode(next);
    qc.clear();
    showToast(
      next === "sandbox"
        ? "Switched to Sandbox Catalogue (isolated editable namespace)"
        : "Switched to Official Catalogue (immutable competition dataset)",
      "info",
    );
  };

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, [theme]);

  useEffect(() => {
    setDevMenuOpen(false);
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!devMenuOpen) return;
    const onPointer = (e: MouseEvent) => {
      if (devMenuRef.current && !devMenuRef.current.contains(e.target as Node)) {
        setDevMenuOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDevMenuOpen(false);
    };
    window.addEventListener("mousedown", onPointer);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onPointer);
      window.removeEventListener("keydown", onKey);
    };
  }, [devMenuOpen]);

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-main)] text-[var(--text-primary)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-[var(--accent)] focus:px-3 focus:py-2 focus:text-white"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--bg-main)]/95 backdrop-blur-xs">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-6">
            <Link to="/" className="flex items-center gap-2.5 font-display text-base font-bold tracking-tight">
              <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--accent)]">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              </span>
              <span>RealityCheck</span>
            </Link>

            <nav className="hidden lg:flex items-center gap-1" aria-label="Primary navigation">
              {PRIMARY_NAV.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]/60"
                    }`
                  }
                >
                  {item.label}
                  {item.to === "/compare" && compareIds.length > 0 ? ` (${compareIds.length})` : ""}
                </NavLink>
              ))}

              {/* Grouped Developer / Verification Tools Menu */}
              <div ref={devMenuRef} className="relative">
                <button
                  type="button"
                  onClick={() => setDevMenuOpen((v) => !v)}
                  aria-expanded={devMenuOpen}
                  aria-haspopup="menu"
                  className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                    isDevRoute || devMenuOpen
                      ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]/60"
                  }`}
                >
                  <Wrench className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
                  Verification & Lab
                  <ChevronDown className={`h-3.5 w-3.5 transition-transform ${devMenuOpen ? "rotate-180" : ""}`} aria-hidden="true" />
                </button>

                <AnimatePresence>
                  {devMenuOpen && (
                    <motion.div
                      variants={dropdownReveal}
                      initial="hidden"
                      animate="visible"
                      exit="exit"
                      role="menu"
                      aria-label="Developer and evaluation tools"
                      className="absolute left-0 mt-1.5 w-64 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-1.5 shadow-[var(--shadow-elevated)]"
                    >
                      {DEVELOPER_NAV.map((item) => (
                        <NavLink
                          key={item.to}
                          to={item.to}
                          role="menuitem"
                          className={({ isActive }) =>
                            `block rounded-lg px-3 py-2 transition-colors ${
                              isActive
                                ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]"
                                : "hover:bg-[var(--bg-secondary)]/70"
                            }`
                          }
                        >
                          <p className="text-sm font-medium text-[var(--text-primary)]">{item.label}</p>
                          <p className="text-xs text-[var(--text-secondary)]">{item.desc}</p>
                        </NavLink>
                      ))}
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleToggleMode}
              title={
                catalogueMode === "sandbox"
                  ? "Sandbox Catalogue active (editable, isolated from official files). Click to switch back to Official."
                  : "Official Catalogue active (immutable 5,000 products). Click to switch to Sandbox demo mode."
              }
              aria-label="Toggle catalogue mode between Official and Sandbox"
              className={`rc-pressable hidden sm:inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                catalogueMode === "sandbox"
                  ? "border-[var(--warning)]/40 bg-[var(--warning-bg)] text-[var(--warning)]"
                  : "border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              <Database className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {catalogueMode === "sandbox"
                  ? `Sandbox${modeQ.data?.sandbox_revision ? ` rev ${modeQ.data.sandbox_revision}` : ""}`
                  : "Official"}
              </span>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              className="rc-pressable rounded-lg border border-[var(--border)] bg-[var(--bg-card)] p-2 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
              aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>

            <Link
              to="/assistant"
              className="rc-pressable hidden sm:inline-flex items-center rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-sm font-medium text-white hover:bg-[var(--accent-hover)] transition-colors"
            >
              Ask RealityCheck
            </Link>

            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              className="rc-pressable rounded-lg border border-[var(--border)] bg-[var(--bg-card)] p-2 text-[var(--text-secondary)] lg:hidden"
              aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={mobileOpen}
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <AnimatePresence initial={false}>
          {mobileOpen && (
            <motion.nav
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: "auto" }}
              exit={{ opacity: 0, height: 0 }}
              transition={{ duration: 0.18, ease: MOTION_EASE }}
              className="overflow-hidden border-t border-[var(--border)] bg-[var(--bg-main)] px-4 py-3 lg:hidden"
              aria-label="Mobile navigation"
            >
              <div className="flex flex-col gap-1">
                {PRIMARY_NAV.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      `rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                        isActive
                          ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]"
                          : "text-[var(--text-secondary)]"
                      }`
                    }
                  >
                    {item.label}
                    {item.to === "/compare" && compareIds.length > 0 ? ` (${compareIds.length})` : ""}
                  </NavLink>
                ))}
                <div className="my-1.5 border-t border-[var(--border)] pt-1.5">
                  <p className="px-3 pb-1 text-[11px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
                    Verification & Lab
                  </p>
                  {DEVELOPER_NAV.map((item) => (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      className={({ isActive }) =>
                        `block rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                          isActive
                            ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]"
                            : "text-[var(--text-secondary)]"
                        }`
                      }
                    >
                      {item.label}
                    </NavLink>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={handleToggleMode}
                  className={`mt-1 inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium ${
                    catalogueMode === "sandbox"
                      ? "border-[var(--warning)]/40 bg-[var(--warning-bg)] text-[var(--warning)]"
                      : "border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)]"
                  }`}
                >
                  <Database className="h-3.5 w-3.5" aria-hidden="true" />
                  Mode: {catalogueMode === "sandbox" ? "Sandbox (Editable)" : "Official (Immutable)"}
                </button>
                <Link
                  to="/assistant"
                  className="rc-pressable mt-1 rounded-lg bg-[var(--accent)] px-3 py-2 text-center text-sm font-medium text-white"
                >
                  Ask RealityCheck
                </Link>
              </div>
            </motion.nav>
          )}
        </AnimatePresence>
      </header>

      <main id="main-content" className="flex-1">
        <Outlet />
      </main>

      <footer className="border-t border-[var(--border)] bg-[var(--bg-secondary)] py-6 text-xs text-[var(--text-secondary)]">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
            <span>RealityCheck · Saffron Retail Group Grounded Assistant</span>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <Link to="/admin" className="hover:text-[var(--text-primary)]">
              Admin Portal
            </Link>
            <Link to="/evaluation" className="hover:text-[var(--text-primary)]">
              EvalLab
            </Link>
            <Link to="/verification" className="hover:text-[var(--text-primary)]">
              FactGate Lab
            </Link>
            <Link to="/system" className="hover:text-[var(--text-primary)]">
              System Status
            </Link>
            <span>Team Infinity Matrix</span>
          </div>
        </div>
      </footer>
      <ToastHost />
    </div>
  );
}
