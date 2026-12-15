import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import { Menu, Moon, ShieldCheck, Sun, X } from "lucide-react";
import { ToastHost } from "@/components/ToastHost";
import { MOTION_EASE } from "@/lib/motion";
import { useUIStore } from "@/store/useUIStore";

const NAV_ITEMS = [
  { to: "/", label: "Discover", end: true },
  { to: "/catalogue", label: "Catalogue" },
  { to: "/compare", label: "Compare" },
  { to: "/policies", label: "Store Policies" },
  { to: "/evaluation", label: "EvalLab" },
  { to: "/verification", label: "FactGate Lab" },
];

export function Layout() {
  const { theme, toggleTheme, compareIds } = useUIStore();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, [theme]);

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-main)] text-[var(--text-primary)]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-[var(--accent)] focus:px-3 focus:py-2 focus:text-white"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-40 border-b border-[var(--border)] bg-[var(--bg-main)]/95 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-8">
            <Link to="/" className="flex items-center gap-2 font-display text-lg font-bold tracking-tight">
              <span className="flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--accent)]">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
              </span>
              <span>RealityCheck</span>
            </Link>

            <nav className="hidden lg:flex items-center gap-1" aria-label="Primary navigation">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`
                  }
                >
                  {item.label}
                  {item.to === "/compare" && compareIds.length > 0 ? ` (${compareIds.length})` : ""}
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              className="rc-pressable rounded-md border border-[var(--border)] p-2 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
              aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>

            <Link
              to="/assistant"
              className="rc-pressable hidden sm:inline-flex items-center rounded-md bg-[var(--accent)] px-3.5 py-2 text-sm font-medium text-white hover:bg-[var(--accent-hover)] transition-colors"
            >
              Ask RealityCheck
            </Link>

            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              className="rc-pressable rounded-md border border-[var(--border)] p-2 text-[var(--text-secondary)] lg:hidden"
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
              transition={{ duration: 0.2, ease: MOTION_EASE }}
              className="overflow-hidden border-t border-[var(--border)] bg-[var(--bg-main)] px-4 py-3 lg:hidden"
              aria-label="Mobile navigation"
            >
              <div className="flex flex-col gap-1">
                {NAV_ITEMS.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={() => setMobileOpen(false)}
                    className={({ isActive }) =>
                      `rounded-md px-3 py-2 text-sm font-medium transition-colors ${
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
                <Link
                  to="/assistant"
                  onClick={() => setMobileOpen(false)}
                  className="rc-pressable mt-2 rounded-md bg-[var(--accent)] px-3 py-2 text-center text-sm font-medium text-white"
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

      <footer className="border-t border-[var(--border)] bg-[var(--bg-secondary)]">
        <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-8 text-xs text-[var(--text-secondary)] sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <div className="space-y-1">
            <p className="font-display text-sm font-semibold text-[var(--text-primary)]">
              RealityCheck · Saffron Retail Group
            </p>
            <p>Team Infinity Matrix · ZENITH’26 · Problem Statement RT-03</p>
          </div>
          <nav className="flex flex-wrap items-center gap-5" aria-label="Footer navigation">
            <Link to="/" className="hover:text-[var(--text-primary)]">
              About the project
            </Link>
            <Link to="/evaluation" className="hover:text-[var(--text-primary)]">
              Evaluation
            </Link>
            <Link to="/policies" className="hover:text-[var(--text-primary)]">
              Store policies
            </Link>
            <Link to="/system" className="hover:text-[var(--text-primary)]">
              System status
            </Link>
          </nav>
        </div>
      </footer>
      <ToastHost />
    </div>
  );
}
