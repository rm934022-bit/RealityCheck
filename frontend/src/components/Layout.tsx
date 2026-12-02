import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { Check, Menu, ShieldCheck, X } from "lucide-react";
import { fetchHealth } from "../api/client";
import type { HealthResponse } from "../types/api";

const NAV_ITEMS = [
  { to: "/", label: "Storefront" },
  { to: "/catalogue", label: "Catalogue" },
  { to: "/assistant", label: "Shopping Assistant" },
  { to: "/evaluation", label: "Evaluation" },
];

export function Layout() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  return (
    <div className="min-h-screen flex flex-col bg-[#FAF9F6] text-[#18181B]">
      <header className="sticky top-0 z-40 border-b border-[#E5E5E0] bg-[#FAF9F6]/95 backdrop-blur-sm">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-8">
            <Link to="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
              <span className="flex h-7 w-7 items-center justify-center rounded border border-[#14452F] bg-[#14452F] text-white">
                <Check className="h-4 w-4" strokeWidth={2.2} aria-hidden="true" />
              </span>
              <span className="text-base text-[#18181B]">RealityCheck</span>
            </Link>

            <nav className="hidden md:flex items-center gap-1" aria-label="Primary navigation">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    `px-3 py-1.5 rounded-md text-sm transition-colors ${
                      isActive
                        ? "bg-[#EEF4F0] text-[#14452F] font-medium"
                        : "text-[#52525B] hover:text-[#18181B] hover:bg-[#F3F1EC]"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-3">
            {health && (
              <div className="hidden sm:flex items-center gap-2 rounded border border-[#E5E5E0] bg-white px-2.5 py-1 text-[11px] font-mono text-[#52525B]">
                <ShieldCheck className="h-3.5 w-3.5 text-[#14452F]" aria-hidden="true" />
                <span>
                  {health.product_count} SKUs ·{" "}
                  {health.is_synthetic ? "Synthetic Dev Data" : health.dataset_source}
                </span>
              </div>
            )}

            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              className="md:hidden rounded-md p-2 text-[#52525B] hover:bg-[#F3F1EC]"
              aria-label="Toggle navigation menu"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {mobileOpen && (
          <nav
            className="md:hidden border-t border-[#E5E5E0] bg-[#FAF9F6] px-4 py-3 space-y-1"
            aria-label="Mobile navigation"
          >
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `block px-3 py-2 rounded-md text-sm ${
                    isActive
                      ? "bg-[#EEF4F0] text-[#14452F] font-medium"
                      : "text-[#52525B] hover:bg-[#F3F1EC]"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <footer className="border-t border-[#E5E5E0] bg-[#FAF9F6]">
        <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-6 text-xs text-[#71717A] sm:flex-row sm:items-center sm:justify-between sm:px-6 lg:px-8">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span className="font-medium text-[#18181B]">RealityCheck</span>
            <span>ZENITH&apos;26 · Track: Retail (RT-03)</span>
            <span>Team Infinity Matrix · Bannari Amman Institute of Technology</span>
          </div>
          <div className="font-mono text-[11px]">
            {health
              ? `Dataset: ${health.dataset_source} | Policies: ${health.policy_label}`
              : "Connecting to verification backend..."}
          </div>
        </div>
      </footer>
    </div>
  );
}
