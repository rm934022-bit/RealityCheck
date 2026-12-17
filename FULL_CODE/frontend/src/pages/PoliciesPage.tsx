import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { ChevronDown, ChevronRight, MessageSquare, Search } from "lucide-react";
import { api } from "@/api/client";
import { MOTION_EASE } from "@/lib/motion";

export default function PoliciesPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [collapsedParents, setCollapsedParents] = useState<Record<string, boolean>>({});

  const polQ = useQuery({
    queryKey: ["policies"],
    queryFn: ({ signal }) => api.listPolicies(signal),
  });

  const sections = polQ.data?.sections ?? [];
  const parents = sections.filter((s) => s.is_parent);
  const subsByParent = useMemo(() => {
    const map: Record<string, typeof sections> = {};
    for (const s of sections) {
      if (!s.is_parent && s.parent_section_id) {
        map[s.parent_section_id] = map[s.parent_section_id] || [];
        map[s.parent_section_id].push(s);
      }
    }
    return map;
  }, [sections]);

  const qLow = search.trim().toLowerCase();
  const matchesSearch = (title: string, text: string, id: string) =>
    !qLow || title.toLowerCase().includes(qLow) || text.toLowerCase().includes(qLow) || id.includes(qLow);

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="rc-page-heading text-[var(--text-primary)]">Official Store Policies</h1>
          <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
            Saffron Retail Group (policy.md) ·{" "}
            {polQ.data
              ? `${polQ.data.parent_section_count} sections, ${polQ.data.subsection_count} subsections`
              : polQ.isError
                ? "Policy index unavailable"
                : "Loading policy sections…"}
          </p>
        </div>

        <div className="relative w-full sm:w-80">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search policies (e.g. COD, warranty, 6.2)…"
            aria-label="Search store policies"
            className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] py-2 pl-9 pr-3 text-sm"
          />
        </div>
      </div>

      {polQ.isLoading ? (
        <p className="text-sm text-[var(--text-secondary)]">Loading store policies…</p>
      ) : polQ.isError ? (
        <p className="text-sm text-[var(--danger)]">Failed to load official policy document.</p>
      ) : (
        <div className="grid gap-8 lg:grid-cols-12">
          {/* Section Navigation */}
          <aside className="lg:col-span-3">
            <nav className="sticky top-20 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 space-y-1.5 text-xs" aria-label="Policy sections">
              <p className="mb-2 font-display text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                Sections
              </p>
              {parents.map((par) => (
                <a
                  key={par.section_id}
                  href={`#sec-${par.section_id}`}
                  className="block rounded px-2 py-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
                >
                  <span className="font-mono-code text-[var(--accent)]">{par.section_id}.</span> {par.title}
                </a>
              ))}
            </nav>
          </aside>

          {/* Policy Content */}
          <div className="space-y-4 lg:col-span-9">
            {parents.map((par) => {
              const subs = (subsByParent[par.section_id] ?? []).filter((s) =>
                matchesSearch(s.title, s.raw_text, s.section_id),
              );
              const parentMatches = matchesSearch(par.title, par.raw_text, par.section_id);
              if (!parentMatches && subs.length === 0) return null;
              const isCollapsed = collapsedParents[par.section_id] ?? false;

              return (
                <section
                  key={par.section_id}
                  id={`sec-${par.section_id}`}
                  className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)]"
                >
                  <button
                    type="button"
                    onClick={() =>
                      setCollapsedParents((prev) => ({ ...prev, [par.section_id]: !isCollapsed }))
                    }
                    className="flex w-full items-center justify-between p-5 text-left"
                    aria-expanded={!isCollapsed}
                  >
                    <div>
                      <span className="font-mono-code text-xs text-[var(--accent)]">Section {par.section_id}</span>
                      <h2 className="font-display text-lg font-semibold">{par.title}</h2>
                    </div>
                    {isCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                  </button>

                  <AnimatePresence initial={false}>
                    {!isCollapsed && (
                      <motion.div
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: "auto" }}
                        exit={{ opacity: 0, height: 0 }}
                        transition={{ duration: 0.22, ease: MOTION_EASE }}
                        className="overflow-hidden divide-y divide-[var(--border)] border-t border-[var(--border)]"
                      >
                        {subs.map((sub) => (
                          <div key={sub.section_id} id={`sec-${sub.section_id}`} className="p-5 space-y-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h3 className="font-display text-sm font-semibold">
                                <span className="font-mono-code text-[var(--accent)] mr-1.5">{sub.section_id}</span>
                                {sub.title}
                              </h3>
                              <button
                                type="button"
                                onClick={() =>
                                  navigate(
                                    `/assistant?q=${encodeURIComponent(`Explain store policy ${sub.section_id} (${sub.title})`)}`,
                                  )
                                }
                                className="rc-pressable inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2.5 py-1 text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)]"
                              >
                                <MessageSquare className="h-3 w-3" /> Ask about this policy
                              </button>
                            </div>
                            <p className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--text-secondary)]">
                              {sub.raw_text}
                            </p>
                          </div>
                        ))}
                      </motion.div>
                    )}
                  </AnimatePresence>
                </section>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
