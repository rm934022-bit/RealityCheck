import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Search, XCircle } from "lucide-react";
import { api } from "@/api/client";
import { BrandLogo } from "@/components/BrandLogo";
import { ProductCard } from "@/components/ProductCard";

const SAMPLE_QUERIES = [
  "Show in stock Wireless Earbuds under ₹2,000",
  "Cheapest Yoga Mats in stock",
  "Cash on delivery kitne rupaye tak available hai?",
  "Can I return wireless earbuds after breaking the hygiene seal?",
];

export default function HomePage() {
  const navigate = useNavigate();
  const [heroQuery, setHeroQuery] = useState("");

  const categoriesQ = useQuery({
    queryKey: ["categories"],
    queryFn: ({ signal }) => api.getCategories(signal),
  });

  const featuredQ = useQuery({
    queryKey: ["featured-products"],
    queryFn: ({ signal }) =>
      api.listProducts({ limit: 4, offset: 0, sort_by: "product_id", sort_dir: "asc" }, signal),
  });

  const evalQ = useQuery({
    queryKey: ["eval-summary"],
    queryFn: ({ signal }) => api.getEvaluationSummary(signal),
  });

  const handleHeroSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = heroQuery.trim();
    if (!trimmed) {
      navigate("/assistant");
      return;
    }
    navigate(`/assistant?q=${encodeURIComponent(trimmed)}`);
  };

  const devEval = evalQ.data?.summary.official_dev_evaluation;
  const genEval = evalQ.data?.summary.generalization_benchmark_150;
  const latency = evalQ.data?.latency_profile;

  return (
    <div className="divide-y divide-[var(--border)]">
      {/* Editorial Hero */}
      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-24 lg:px-8">
        <div className="grid items-center gap-12 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-7">
            <p className="text-xs font-semibold uppercase tracking-widest text-[var(--accent)]">
              Understand · Retrieve · Verify · Prove
            </p>
            <h1 className="rc-hero-heading text-[var(--text-primary)]">
              Shop with certainty.
            </h1>
            <p className="max-w-2xl rc-conversation-text text-[var(--text-secondary)]">
              A grounded conversational shopping assistant that verifies every price, specification, and store policy
              against the official catalogue before displaying an answer.
            </p>

            <form onSubmit={handleHeroSubmit} className="flex flex-col gap-2.5 sm:flex-row">
              <label htmlFor="hero-search" className="sr-only">
                Ask RealityCheck a shopping question
              </label>
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]"
                  aria-hidden="true"
                />
                <input
                  id="hero-search"
                  type="text"
                  value={heroQuery}
                  onChange={(e) => setHeroQuery(e.target.value)}
                  placeholder="Ask in English or Hinglish, e.g. 'Black yoga mats under ₹1,000'..."
                  maxLength={500}
                  className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] py-3 pl-10 pr-4 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                />
              </div>
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--accent)] px-5 py-3 text-sm font-medium text-white hover:bg-[var(--accent-hover)] transition-colors"
              >
                Ask RealityCheck
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </form>

            <div className="flex flex-wrap items-center gap-4 pt-1">
              <Link
                to="/catalogue"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--text-primary)] underline decoration-[var(--border-strong)] underline-offset-4 hover:decoration-[var(--accent)]"
              >
                Explore Catalogue (
                {categoriesQ.data
                  ? `${categoriesQ.data.total_products.toLocaleString("en-IN")} products`
                  : categoriesQ.isError
                    ? "catalogue unavailable"
                    : "loading…"}
                )
              </Link>
              <Link
                to="/verification"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                Try FactGate Lab
              </Link>
            </div>
          </div>

          {/* Clean Editorial Verification Illustration (not product photography) */}
          <div className="lg:col-span-5">
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--bg-secondary)] p-6 space-y-4">
              <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-[var(--shadow-subtle)]">
                <p className="text-xs font-medium text-[var(--accent)]">Live Verification Guarantee</p>
                <p className="text-sm font-semibold text-[var(--text-primary)]">
                  Every SKU price & store policy is checked before rendering.
                </p>
                <div className="flex flex-wrap gap-2 pt-1 text-xs">
                  <span className="inline-flex items-center gap-1 rounded-md border border-[var(--verified)]/25 bg-[var(--verified-bg)] px-2 py-0.5 font-medium text-[var(--verified)]">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Facts & relevance verified
                  </span>
                  <span className="rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 font-medium text-[var(--text-secondary)]">
                    Offline SQLite + FAISS
                  </span>
                </div>
              </div>
              <svg
                viewBox="0 0 400 165"
                className="h-auto w-full"
                role="img"
                aria-label="Abstract architectural material blocks representing catalogue verification"
              >
                <rect x="16" y="16" width="172" height="120" rx="12" fill="var(--bg-card)" stroke="var(--border-strong)" />
                <rect x="34" y="36" width="68" height="8" rx="4" fill="var(--accent)" opacity="0.85" />
                <rect x="34" y="56" width="124" height="6" rx="3" fill="var(--border-strong)" />
                <rect x="34" y="70" width="96" height="6" rx="3" fill="var(--border)" />
                <rect x="34" y="98" width="76" height="18" rx="6" fill="var(--verified-bg)" />

                <rect x="210" y="28" width="174" height="120" rx="12" fill="var(--bg-card)" stroke="var(--accent)" />
                <rect x="230" y="50" width="92" height="8" rx="4" fill="var(--text-primary)" opacity="0.8" />
                <rect x="230" y="70" width="132" height="6" rx="3" fill="var(--border-strong)" />
                <rect x="230" y="84" width="108" height="6" rx="3" fill="var(--border)" />
                <circle cx="352" cy="116" r="10" fill="var(--verified-bg)" stroke="var(--verified)" />
              </svg>
            </div>
          </div>
        </div>
      </section>

      {/* A. Discover the catalogue */}
      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="font-display text-2xl font-bold">Discover the catalogue</h2>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">
              Live category counts directly from Saffron Retail Group’s authoritative catalogue.
            </p>
          </div>
          <Link to="/catalogue" className="text-sm font-medium text-[var(--accent)] hover:underline">
            Browse all products →
          </Link>
        </div>

        {categoriesQ.isLoading ? (
          <p className="text-sm text-[var(--text-secondary)]">Loading catalogue categories…</p>
        ) : categoriesQ.isError ? (
          <p className="text-sm text-[var(--danger)]">Unable to reach backend catalogue service.</p>
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {categoriesQ.data?.categories.map((cat) => (
              <Link
                key={cat.category}
                to={`/catalogue?category=${encodeURIComponent(cat.category)}`}
                className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 transition-colors hover:border-[var(--accent)]"
              >
                <p className="font-display text-sm font-semibold text-[var(--text-primary)]">{cat.category}</p>
                <p className="mt-1 text-xs tabular-nums text-[var(--text-secondary)]">
                  {cat.product_count.toLocaleString("en-IN")} products · {cat.sub_categories.length} lines
                </p>
              </Link>
            ))}
          </div>
        )}
      </section>

      {/* B. Find what fits your needs */}
      <section className="bg-[var(--bg-secondary)]">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
          <h2 className="font-display text-2xl font-bold">Find what fits your needs</h2>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Launch any real query below to inspect retrieval, action selection, and FactGate verification.
          </p>
          <div className="mt-6 grid gap-3 sm:grid-cols-2">
            {SAMPLE_QUERIES.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => navigate(`/assistant?q=${encodeURIComponent(q)}`)}
                className="flex items-center justify-between rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-4 py-3.5 text-left text-sm font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
              >
                <span>{q}</span>
                <ArrowRight className="h-4 w-4 shrink-0 text-[var(--accent)]" aria-hidden="true" />
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* C. Evidence over assumptions */}
      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <h2 className="font-display text-2xl font-bold">Evidence over assumptions</h2>
        <div className="mt-6 grid gap-6 md:grid-cols-2">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-6">
            <div className="flex items-center gap-2 text-sm font-semibold text-[var(--danger)]">
              <XCircle className="h-4 w-4" aria-hidden="true" />
              Typical ungrounded chatbot
            </div>
            <ul className="mt-4 space-y-2.5 text-sm text-[var(--text-secondary)]">
              <li>Guesses selling prices from memory or confuses MRP with selling price.</li>
              <li>Treats missing attributes as “no” or substitutes navy for blue and cotton blend for cotton.</li>
              <li>Answers out-of-catalogue questions with plausible-sounding fiction.</li>
            </ul>
          </div>
          <div className="rounded-xl border border-[var(--verified)]/30 bg-[var(--verified-bg)] p-6">
            <div className="flex items-center gap-2 text-sm font-semibold text-[var(--verified)]">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              RealityCheck grounded assistant
            </div>
            <ul className="mt-4 space-y-2.5 text-sm text-[var(--text-primary)]">
              <li>Applies mandatory SQL constraints before ranking and cites exact SKU IDs & policy subsections.</li>
              <li>Clarifies when matching variants disagree on the asked fact; refuses unsupported requests.</li>
              <li>Verifies every price, attribute, and citation through FactGate & PriceGuard before release.</li>
            </ul>
          </div>
        </div>
      </section>

      {/* D. Featured products (transparent deterministic selection: lowest product_id ASC) */}
      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="font-display text-2xl font-bold">Catalogue selection</h2>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">
              Deterministic sample (first 4 records sorted by authoritative `product_id`).
            </p>
          </div>
          <Link to="/catalogue" className="text-sm font-medium text-[var(--accent)] hover:underline">
            Open full catalogue →
          </Link>
        </div>
        {featuredQ.isLoading ? (
          <p className="text-sm text-[var(--text-secondary)]">Loading catalogue sample…</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {featuredQ.data?.items.map((p) => (
              <ProductCard key={p.product_id} product={p} />
            ))}
          </div>
        )}
      </section>

      {/* E. How RealityCheck works */}
      <section className="bg-[var(--bg-secondary)]">
        <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
          <h2 className="font-display text-2xl font-bold">How RealityCheck works</h2>
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { step: "01", title: "Understand", desc: "Bilingual English & Hinglish parsing, strict budget bounds, and entity resolution." },
              { step: "02", title: "Retrieve", desc: "SQL pre-filtering + FTS5 BM25, RapidFuzz, and offline MiniLM FAISS fusion." },
              { step: "03", title: "Verify", desc: "Variant fact agreement across all matches + FactGate PriceGuard & PolicyVerifier." },
              { step: "04", title: "Prove", desc: "Structured citations, stated prices/facts, and inspectable verification diagnostics." },
            ].map((item) => (
              <div key={item.step} className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5">
                <span className="font-mono-code text-xs text-[var(--accent)]">{item.step}</span>
                <h3 className="mt-1 font-display text-base font-semibold">{item.title}</h3>
                <p className="mt-1.5 text-sm text-[var(--text-secondary)]">{item.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* F. Performance (retrieved live from /api/v1/evaluation/summary) */}
      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="font-display text-2xl font-bold">Measured evaluation performance</h2>
            <p className="mt-1 text-sm text-[var(--text-secondary)]">
              Retrieved directly from stored Phase 6 evaluation reports.
            </p>
          </div>
          <Link to="/evaluation" className="text-sm font-medium text-[var(--accent)] hover:underline">
            Open EvalLab →
          </Link>
        </div>

        {evalQ.isLoading ? (
          <p className="mt-6 text-sm text-[var(--text-secondary)]">Loading evaluation metrics…</p>
        ) : evalQ.isError || !devEval ? (
          <p className="mt-6 text-sm text-[var(--text-secondary)]">
            Evaluation metrics unavailable while backend is offline.
          </p>
        ) : (
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5">
              <p className="text-xs text-[var(--text-secondary)]">Official Dev Score (n=40)</p>
              <p className="mt-2 font-display text-3xl font-bold tabular-nums">
                {devEval.primary_score.toFixed(4)}
              </p>
              <p className="mt-1 text-xs text-[var(--verified)]">Hallucinated prices: {devEval.hallucinated_prices}</p>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5">
              <p className="text-xs text-[var(--text-secondary)]">Generalization (synthetic, n={genEval?.total_cases})</p>
              <p className="mt-2 font-display text-3xl font-bold tabular-nums">
                {genEval?.passed_cases}/{genEval?.total_cases}
              </p>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">0 constraint violations</p>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5">
              <p className="text-xs text-[var(--text-secondary)]">Warm Mean / P95 Latency</p>
              <p className="mt-2 font-display text-3xl font-bold tabular-nums">
                {latency?.mean_ms} <span className="text-base font-normal">ms</span>
              </p>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                P95 {latency?.p95_ms} ms · FactGate {latency?.mean_factgate_ms} ms
              </p>
            </div>
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5">
              <p className="text-xs text-[var(--text-secondary)]">Instruction LLM Tokens</p>
              <p className="mt-2 font-display text-3xl font-bold tabular-nums">
                {devEval.tokens_in + devEval.tokens_out}
              </p>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">Offline deterministic default</p>
            </div>
          </div>
        )}
      </section>

      {/* G. Final CTA */}
      <section className="mx-auto max-w-7xl px-4 py-16 text-center sm:px-6 lg:px-8">
        <BrandLogo className="mx-auto h-8 w-8 text-[var(--accent)]" />
        <h2 className="mt-3 font-display text-2xl font-bold">Start a conversation with RealityCheck</h2>
        <p className="mx-auto mt-2 max-w-xl text-sm text-[var(--text-secondary)]">
          Every answer cites its exact SKU or policy subsection and passes FactGate verification before display.
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <Link
            to="/assistant"
            className="rounded-lg bg-[var(--accent)] px-5 py-2.5 text-sm font-medium text-white hover:bg-[var(--accent-hover)]"
          >
            Ask RealityCheck
          </Link>
          <Link
            to="/policies"
            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-5 py-2.5 text-sm font-medium text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]"
          >
            Read Store Policies
          </Link>
        </div>
      </section>
    </div>
  );
}
