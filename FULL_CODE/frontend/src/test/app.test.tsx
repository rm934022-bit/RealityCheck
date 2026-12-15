import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "@/components/Layout";
import { FactGateBadge } from "@/components/FactGateBadge";
import { ProductCard } from "@/components/ProductCard";
import { EvidenceInspector } from "@/components/EvidenceInspector";
import { ProgressiveMarkdown } from "@/components/ProgressiveMarkdown";
import { CitationPill } from "@/components/CitationPopover";
import { ToastHost } from "@/components/ToastHost";
import CataloguePage from "@/pages/CataloguePage";
import { useUIStore } from "@/store/useUIStore";
import type { ProductOut } from "@/api/types";

const SAMPLE_PROD: ProductOut = {
  product_id: "SKU-JRA5EIMA",
  title: "Boltek AmberFit 900 Bluetooth Speaker",
  brand: "Boltek",
  category: "Electronics Accessories",
  sub_category: "Bluetooth Speakers",
  description: "Compact portable speaker.",
  attributes: { colour: "black", warranty_months: 6 },
  price_inr: 549,
  mrp_inr: 1099,
  discount_inr: 550,
  stock_status: "in_stock",
  rating: null,
  review_count: 0,
};

function renderWithProviders(ui: React.ReactElement, initialEntries = ["/"]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("RealityCheck Frontend Components", () => {
  beforeEach(() => {
    useUIStore.setState({ theme: "light", compareIds: [], sessions: [], activeConversationId: null });
    vi.restoreAllMocks();
  });

  it("renders navigation, footer, and toggles light/dark theme", () => {
    renderWithProviders(
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<div>HomeContent</div>} />
        </Route>
      </Routes>,
    );
    expect(screen.getByText("RealityCheck")).toBeInTheDocument();
    expect(screen.getByText("EvalLab")).toBeInTheDocument();
    expect(screen.getByText("Team Infinity Matrix · ZENITH’26 · Problem Statement RT-03")).toBeInTheDocument();

    const themeBtn = screen.getByLabelText(/Switch to dark theme/i);
    fireEvent.click(themeBtn);
    expect(useUIStore.getState().theme).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("renders FactGateBadge distinctly for all verification states", () => {
    const { rerender } = render(<FactGateBadge status="VERIFIED" />);
    expect(screen.getByText("Facts & relevance verified")).toBeInTheDocument();

    rerender(
      <FactGateBadge
        status="VERIFIED"
        verification={{
          claims_checked: 2,
          claims_verified: 2,
          claims_repaired: 0,
          claims_blocked: 0,
          invalid_citations_detected: 0,
          constraint_violations_detected: 0,
          verification_latency_ms: 0.1,
          release_status: "VERIFIED",
          passed_without_modification: true,
          degraded_action: false,
          facts_verified: true,
          relevance_verified: false,
          verification_scope: "facts_only",
          adjustments: [],
          claim_results: [],
          factgate_version: "realitycheck-2.1-factgate-v2",
        }}
      />,
    );
    expect(screen.getByText("Facts verified · Relevance unverified")).toBeInTheDocument();

    rerender(<FactGateBadge status="REPAIRED" />);
    expect(screen.getByText("Repaired by FactGate")).toBeInTheDocument();

    rerender(<FactGateBadge status="BLOCKED" />);
    expect(screen.getByText("Blocked")).toBeInTheDocument();

    rerender(<FactGateBadge status="UNAVAILABLE" />);
    expect(screen.getByText("Verification unavailable")).toBeInTheDocument();
  });

  it("renders ProductCard with exact prices, missing rating semantics, and compare toggle", () => {
    renderWithProviders(<ProductCard product={SAMPLE_PROD} />);
    expect(screen.getByText("₹549")).toBeInTheDocument();
    expect(screen.getByText("₹1,099")).toBeInTheDocument();
    expect(screen.getByText("No reviews yet (0)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Compare/i }));
    expect(useUIStore.getState().compareIds).toEqual(["SKU-JRA5EIMA"]);
  });

  it("shows backend unavailable state gracefully on CataloguePage", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network error"));
    renderWithProviders(<CataloguePage />);
    await waitFor(() => {
      expect(screen.getByText(/Failed to load catalogue products/i)).toBeInTheDocument();
    });
  });

  it("renders EvidenceInspector with FactGate diagnostics and structured claims", () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(SAMPLE_PROD), { status: 200, headers: { "Content-Type": "application/json" } }),
    );
    renderWithProviders(
      <EvidenceInspector
        selected={{
          response: {
            question_id: "Q-1",
            action: "answer",
            answer_text: "SKU-JRA5EIMA costs ₹549.",
            cited_product_ids: ["SKU-JRA5EIMA"],
            cited_policy_sections: [],
            stated_prices: [{ product_id: "SKU-JRA5EIMA", price_inr: 549 }],
            stated_facts: [{ product_id: "SKU-JRA5EIMA", field: "warranty_months", value: 6 }],
            latency_ms: 21.4,
            tokens_in: 0,
            tokens_out: 0,
          },
          diagnostics: {
            conversation_id: "C-1",
            turn: 1,
            topic_transition: "NEW_PRODUCT_SEARCH",
            reason_code: "EXACT_PRODUCT_MATCH",
            rule_trace: [],
            llm_used: false,
            llm_tokens_in: 0,
            llm_tokens_out: 0,
            parsing_latency_ms: 1.5,
            retrieval_latency_ms: 12.0,
            decision_and_composition_latency_ms: 2.0,
            verification_latency_ms: 0.4,
            total_latency_ms: 21.4,
            effective_plan: {},
            verification: {
              claims_checked: 3,
              claims_verified: 3,
              claims_repaired: 0,
              claims_blocked: 0,
              invalid_citations_detected: 0,
              constraint_violations_detected: 0,
              verification_latency_ms: 0.4,
              release_status: "VERIFIED",
              passed_without_modification: true,
              degraded_action: false,
              adjustments: [],
              claim_results: [],
              factgate_version: "phase-5-factgate-v1",
            },
          },
        }}
      />,
    );
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("3 / 3")).toBeInTheDocument();
    expect(screen.getByText("SKU-JRA5EIMA.warranty_months")).toBeInTheDocument();
  });

  it("renders ProgressiveMarkdown immediately for historical turns, instant mode, and reduced motion", () => {
    const verifiedText = "**SKU-JRA5EIMA** costs **₹549** (MRP ₹1,099).\n\n- Stock: In Stock\n- Warranty: 6 months";
    const onComplete = vi.fn();

    const { rerender } = render(
      <ProgressiveMarkdown text={verifiedText} animate={false} speed="normal" onRevealComplete={onComplete} />,
    );
    expect(screen.getByText("SKU-JRA5EIMA")).toBeInTheDocument();
    expect(screen.getByText(/₹549/)).toBeInTheDocument();
    expect(screen.getByText(/Warranty: 6 months/)).toBeInTheDocument();
    expect(document.querySelector(".rc-cursor")).toBeNull();

    // Fast/instant live mode must also reveal exact verified copy immediately
    rerender(<ProgressiveMarkdown text={verifiedText} animate={true} speed="instant" />);
    expect(screen.getByText("SKU-JRA5EIMA")).toBeInTheDocument();
    expect(screen.getByText(/₹549/)).toBeInTheDocument();

    // Simulate OS prefers-reduced-motion: reduce
    vi.spyOn(window, "matchMedia").mockImplementation((query: string) => ({
      matches: query.includes("prefers-reduced-motion"),
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
    rerender(<ProgressiveMarkdown text={verifiedText} animate={true} speed="normal" />);
    expect(screen.getByText(/Warranty: 6 months/)).toBeInTheDocument();
    expect(document.querySelector(".rc-cursor")).toBeNull();
  });

  it("supports pausing and skipping progressive reveal without losing verified text", () => {
    const longText =
      "Verified grounded summary for **SKU-JRA5EIMA** priced at ₹549 with genuine manufacturer warranty and local fulfilment coverage across India.";
    const onComplete = vi.fn();

    const { rerender } = render(
      <ProgressiveMarkdown
        text={longText}
        animate={true}
        speed="normal"
        paused={true}
        revealedComplete={false}
        onRevealComplete={onComplete}
      />,
    );
    // Paused right after start should hold without calling onRevealComplete
    expect(onComplete).not.toHaveBeenCalled();

    // Skipping via "Show complete response" (revealedComplete=true) must immediately show 100% of verified facts
    rerender(
      <ProgressiveMarkdown
        text={longText}
        animate={true}
        speed="normal"
        paused={false}
        revealedComplete={true}
        onRevealComplete={onComplete}
      />,
    );
    expect(screen.getByText(/local fulfilment coverage across India/)).toBeInTheDocument();
    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(document.querySelector(".rc-cursor")).toBeNull();
  });

  it("updates responseSpeed preference and shows/clears toast notices via ToastHost", () => {
    useUIStore.setState({ responseSpeed: "normal", toast: null });
    render(<ToastHost />);

    act(() => {
      useUIStore.getState().setResponseSpeed("fast");
      useUIStore.getState().showToast("Response copied to clipboard", "success");
    });
    expect(useUIStore.getState().responseSpeed).toBe("fast");
    expect(useUIStore.getState().toast?.message).toBe("Response copied to clipboard");
    expect(screen.getByRole("status")).toHaveTextContent("Response copied to clipboard");
  });

  it("renders CitationPill and reveals Evidence Inspector on click", () => {
    const onInspect = vi.fn();
    renderWithProviders(
      <CitationPill kind="product" id="SKU-JRA5EIMA" active={false} onInspect={onInspect} />,
    );
    const pill = screen.getByRole("button", { name: "SKU-JRA5EIMA" });
    fireEvent.mouseEnter(pill);
    expect(screen.getByText(/Click to inspect authoritative record for SKU-JRA5EIMA/i)).toBeInTheDocument();
    fireEvent.click(pill);
    expect(onInspect).toHaveBeenCalledTimes(1);
  });
});
