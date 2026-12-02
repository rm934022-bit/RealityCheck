import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Database,
  MessageSquare,
  Search,
  ShieldCheck,
  SlidersHorizontal,
} from "lucide-react";
import { fetchHealth, fetchProducts, formatInr, sendChatMessage } from "../api/client";
import { ProductCard } from "../components/ProductCard";
import { ProductDetailModal } from "../components/ProductDetailModal";
import type { ChatResponse, HealthResponse, ProductRecord } from "../types/api";

const QUICK_EXAMPLES = [
  "Show me cotton shirts under ₹2,000",
  "What's the price of the blue running shoe?",
  "Can I return this after 60 days?",
  "Do you sell iPhones?",
];

export function HomePage() {
  const navigate = useNavigate();
  const [searchInput, setSearchInput] = useState("");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [featured, setFeatured] = useState<ProductRecord[]>([]);
  const [categories, setCategories] = useState<{ name: string; count: number }[]>([]);
  const [selectedProductId, setSelectedProductId] = useState<string | null>(null);

  // Integrated Storefront Assistant state
  const [inlinePrompt, setInlinePrompt] = useState("");
  const [inlineReply, setInlineReply] = useState<ChatResponse | null>(null);
  const [inlineLoading, setInlineLoading] = useState(false);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {});
    fetchProducts({ page_size: 6, sort: "featured" })
      .then((res) => {
        setFeatured(res.items);
        setCategories(res.facets.categories);
      })
      .catch(() => {});
  }, []);

  const handleHeroSearch = (e: FormEvent) => {
    e.preventDefault();
    const q = searchInput.trim();
    if (!q) return;
    navigate(`/assistant?q=${encodeURIComponent(q)}`);
  };

  const runInlineAssistant = async (queryText: string) => {
    const trimmed = queryText.trim();
    if (!trimmed) return;
    setInlineLoading(true);
    try {
      const res = await sendChatMessage({
        message: trimmed,
        conversation_id: inlineReply?.conversation_id ?? null,
      });
      setInlineReply(res);
      setInlinePrompt("");
    } finally {
      setInlineLoading(false);
    }
  };

  const handleInlineSubmit = (e: FormEvent) => {
    e.preventDefault();
    void runInlineAssistant(inlinePrompt);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8 space-y-16">
      {/* Editorial Storefront Search & Heading */}
      <section className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:items-start border-b border-[#E5E5E0] pb-12">
        <div className="lg:col-span-7 space-y-6">
          <div className="space-y-3">
            <p className="text-xs font-mono uppercase tracking-widest text-[#14452F]">
              Evidence-Grounded Retail Storefront · RT-03
            </p>
            <h1 className="text-3xl sm:text-4xl font-semibold tracking-tight text-[#18181B]">
              Find what fits. Know what&apos;s true.
            </h1>
            <p className="max-w-xl text-sm sm:text-base leading-relaxed text-[#52525B]">
              Every price, stock count, product specification, and return rule is retrieved from the
              verified store database and checked deterministically before display.
            </p>
          </div>

          <form onSubmit={handleHeroSearch} className="space-y-3">
            <div className="flex flex-col sm:flex-row gap-2">
              <div className="relative flex-1">
                <Search
                  className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#71717A]"
                  aria-hidden="true"
                />
                <input
                  type="text"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Try: Black cotton shirts under ₹2,000 or return policy after 60 days"
                  aria-label="Natural-language product and policy search"
                  className="w-full rounded-md border border-[#E5E5E0] bg-white py-2.5 pl-10 pr-4 text-sm text-[#18181B] placeholder:text-[#71717A] focus:border-[#14452F] focus:outline-none"
                />
              </div>
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-2 rounded-md bg-[#14452F] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#0F3524] transition-colors shrink-0"
              >
                Ask Assistant
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>
              <Link
                to={searchInput.trim() ? `/catalogue?q=${encodeURIComponent(searchInput.trim())}` : "/catalogue"}
                className="inline-flex items-center justify-center gap-2 rounded-md border border-[#E5E5E0] bg-white px-4 py-2.5 text-sm font-medium text-[#18181B] hover:bg-[#F3F1EC] transition-colors shrink-0"
              >
                <SlidersHorizontal className="h-4 w-4 text-[#52525B]" aria-hidden="true" />
                Browse Catalogue
              </Link>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs text-[#71717A]">
              <span>Examples:</span>
              {QUICK_EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => void runInlineAssistant(ex)}
                  className="rounded border border-[#E5E5E0] bg-white px-2.5 py-1 text-xs text-[#52525B] hover:border-[#18181B]/35 hover:text-[#18181B] transition-colors"
                >
                  {ex}
                </button>
              ))}
            </div>
          </form>

          {health?.is_synthetic && (
            <div className="rounded-md border border-[#E5E5E0] bg-[#F3F1EC] px-4 py-3 text-xs text-[#52525B] flex items-start gap-2.5">
              <Database className="h-4 w-4 mt-0.5 shrink-0 text-[#14452F]" aria-hidden="true" />
              <div>
                <span className="font-medium text-[#18181B]">Development Catalogue Active:</span>{" "}
                Currently serving {health.product_count} synthetic development products (
                <span className="font-mono">{health.dataset_source}</span>) and{" "}
                {health.policy_section_count} demonstration policy sections (
                <span className="font-mono">{health.policy_label}</span>) until the official 5,000-SKU
                competition dataset is loaded into <span className="font-mono">data/official/</span>.
              </div>
            </div>
          )}
        </div>

        {/* Integrated Compact AI Shopping Assistant */}
        <div className="lg:col-span-5 rounded-md border border-[#E5E5E0] bg-white">
          <div className="flex items-center justify-between border-b border-[#E5E5E0] px-4 py-3">
            <div className="flex items-center gap-2">
              <MessageSquare className="h-4 w-4 text-[#14452F]" aria-hidden="true" />
              <span className="text-sm font-medium text-[#18181B]">Quick Verification Assistant</span>
            </div>
            <Link
              to="/assistant"
              className="text-xs font-medium text-[#14452F] hover:underline inline-flex items-center gap-1"
            >
              Full Workspace
              <ArrowRight className="h-3 w-3" />
            </Link>
          </div>

          <div className="p-4 space-y-4">
            {!inlineReply ? (
              <div className="rounded border border-dashed border-[#E5E5E0] bg-[#FAF9F6] p-4 text-xs text-[#52525B] space-y-1.5">
                <p className="font-medium text-[#18181B]">Live database-backed answers</p>
                <p>
                  Ask about available products, budgets, comparisons, or store return/warranty rules.
                  If evidence is missing or ambiguous, the assistant clarifies or refuses rather than guessing.
                </p>
              </div>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[11px] uppercase tracking-wider text-[#14452F]">
                    {inlineReply.response_type.replace("_", " ")}
                  </span>
                  <span className="font-mono text-[11px] text-[#71717A] tabular-nums">
                    {inlineReply.telemetry.latency_ms.toFixed(1)} ms ·{" "}
                    {inlineReply.verification.passed ? "Verified" : "Corrected"}
                  </span>
                </div>

                <p className="whitespace-pre-line text-sm leading-relaxed text-[#18181B]">
                  {inlineReply.answer_text}
                </p>

                {inlineReply.products.length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    {inlineReply.products.slice(0, 3).map((p) => (
                      <button
                        key={p.product_id}
                        type="button"
                        onClick={() => setSelectedProductId(p.product_id)}
                        className="flex w-full items-center justify-between rounded border border-[#E5E5E0] bg-[#FAF9F6] px-3 py-2 text-left hover:border-[#14452F]/40"
                      >
                        <div className="min-w-0 pr-2">
                          <span className="font-mono text-[10px] text-[#71717A] block">
                            {p.product_id}
                          </span>
                          <span className="font-medium text-[#18181B] truncate block">
                            {p.title}
                          </span>
                        </div>
                        <div className="text-right shrink-0 tabular-nums">
                          <span className="font-semibold text-[#18181B] block">
                            {formatInr(p.verified_price_inr)}
                          </span>
                          <span
                            className={`text-[10px] ${
                              p.in_stock ? "text-[#14452F]" : "text-[#991B1B]"
                            }`}
                          >
                            {p.in_stock ? `In stock (${p.stock_qty})` : "Out of stock"}
                          </span>
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {inlineReply.policies.length > 0 && (
                  <div className="rounded border border-[#E5E5E0] bg-[#FAF9F6] p-2.5 text-[11px] text-[#52525B]">
                    <span className="font-mono text-[#14452F] font-medium">
                      {inlineReply.policies[0].section_id}
                    </span>{" "}
                    — {inlineReply.policies[0].title}
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleInlineSubmit} className="flex gap-2">
              <input
                type="text"
                value={inlinePrompt}
                onChange={(e) => setInlinePrompt(e.target.value)}
                placeholder="Ask a quick product or policy question..."
                aria-label="Quick assistant prompt"
                className="flex-1 rounded-md border border-[#E5E5E0] bg-[#FAF9F6] px-3 py-2 text-xs text-[#18181B] placeholder:text-[#71717A] focus:border-[#14452F] focus:outline-none"
              />
              <button
                type="submit"
                disabled={inlineLoading || !inlinePrompt.trim()}
                className="rounded-md bg-[#18181B] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#27272A] disabled:opacity-45 transition-colors"
              >
                {inlineLoading ? "Checking..." : "Verify"}
              </button>
            </form>
          </div>
        </div>
      </section>

      {/* Product Categories */}
      <section className="space-y-5">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-[#18181B]">Browse by Category</h2>
          <Link to="/catalogue" className="text-xs font-medium text-[#14452F] hover:underline">
            View full catalogue
          </Link>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {categories.map((cat) => (
            <Link
              key={cat.name}
              to={`/catalogue?category=${encodeURIComponent(cat.name)}`}
              className="group rounded-md border border-[#E5E5E0] bg-white p-4 transition-colors hover:border-[#14452F]"
            >
              <p className="text-sm font-medium text-[#18181B] group-hover:text-[#14452F]">
                {cat.name}
              </p>
              <p className="mt-1 text-xs font-mono text-[#71717A] tabular-nums">
                {cat.count} products
              </p>
            </Link>
          ))}
        </div>
      </section>

      {/* Featured Catalogue Products */}
      <section className="space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-[#18181B]">Featured Catalogue Items</h2>
            <p className="text-xs text-[#71717A] mt-0.5">
              Live records from SQLite with verified pricing, availability, and applicable policy links.
            </p>
          </div>
          <Link
            to="/catalogue"
            className="inline-flex items-center gap-1 text-xs font-medium text-[#14452F] hover:underline"
          >
            Explore all items
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {featured.map((prod) => (
            <ProductCard key={prod.id} product={prod} onSelect={setSelectedProductId} />
          ))}
        </div>
      </section>

      {/* Concise Explanation of Verified Shopping */}
      <section className="border-t border-[#E5E5E0] pt-10">
        <div className="mb-6">
          <h2 className="text-lg font-semibold text-[#18181B]">How RealityCheck Prevents Hallucinations</h2>
          <p className="text-xs text-[#52525B] mt-1">
            Built for deterministic truthfulness rather than unverified conversational fluency.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div className="rounded-md border border-[#E5E5E0] bg-white p-5 space-y-2">
            <div className="flex items-center gap-2 text-sm font-medium text-[#18181B]">
              <Database className="h-4 w-4 text-[#14452F]" />
              Hybrid Constraint Retrieval
            </div>
            <p className="text-xs leading-relaxed text-[#52525B]">
              SQLite filters exact budgets, colours, materials, and stock before FAISS semantic ranking
              scores relevance, retaining constraints across multi-turn chats.
            </p>
          </div>

          <div className="rounded-md border border-[#E5E5E0] bg-white p-5 space-y-2">
            <div className="flex items-center gap-2 text-sm font-medium text-[#18181B]">
              <ShieldCheck className="h-4 w-4 text-[#14452F]" />
              Deterministic Fact Verification
            </div>
            <p className="text-xs leading-relaxed text-[#52525B]">
              Every SKU ID, price, stock status, specification, and policy citation is checked
              against SQLite records; critical prices and stock render straight from the database.
            </p>
          </div>

          <div className="rounded-md border border-[#E5E5E0] bg-white p-5 space-y-2">
            <div className="flex items-center gap-2 text-sm font-medium text-[#18181B]">
              <CheckCircle2 className="h-4 w-4 text-[#14452F]" />
              Honest Clarification &amp; Refusal
            </div>
            <p className="text-xs leading-relaxed text-[#52525B]">
              Ambiguous queries prompt clarification instead of guessing a single price; missing items
              or unsupported specifications trigger explicit evidence-backed refusals.
            </p>
          </div>
        </div>
      </section>

      <ProductDetailModal
        productId={selectedProductId}
        onClose={() => setSelectedProductId(null)}
      />
    </div>
  );
}
