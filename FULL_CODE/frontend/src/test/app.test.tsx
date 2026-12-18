import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "@/components/Layout";
import { BrandLogo } from "@/components/BrandLogo";
import { CategoryIllustration, resolveIllustrationAsset } from "@/components/CategoryIllustration";
import { MessageFeedbackBar } from "@/components/MessageFeedbackBar";
import { FactGateBadge } from "@/components/FactGateBadge";
import { ProductCard } from "@/components/ProductCard";
import { EvidenceInspector } from "@/components/EvidenceInspector";
import { ProgressiveMarkdown } from "@/components/ProgressiveMarkdown";
import { CitationPill } from "@/components/CitationPopover";
import { ToastHost } from "@/components/ToastHost";
import { validateResponseEvidenceSync } from "@/lib/evidenceSync";
import CataloguePage from "@/pages/CataloguePage";
import AssistantPage from "@/pages/AssistantPage";
import { useUIStore } from "@/store/useUIStore";
import type { ProductOut } from "@/api/types";

const SAMPLE_PROD: ProductOut = {
  product_id: "SKU-JRA5EIMA",
  title: "Boltek AmberFit 900 Bluetooth Speaker",
  brand: "Boltek",
  category: "Electronics Accessories",
  sub_category: "Bluetooth Speakers",
  description: "Compact portable speaker.",
  attributes: { colour: "black", warranty_months: 6, battery_life_hours: 12 },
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

describe("RealityCheck Frontend Components & Evidence Integrity", () => {
  beforeEach(() => {
    useUIStore.setState({
      theme: "light",
      compareIds: [],
      sessions: [],
      activeConversationId: null,
      inspectorOpen: false,
    });
    vi.restoreAllMocks();
  });

  it("renders navigation with grouped lab menu, footer, and toggles light/dark theme", () => {
    renderWithProviders(
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<div>HomeContent</div>} />
        </Route>
      </Routes>,
    );
    expect(screen.getByText("RealityCheck")).toBeInTheDocument();
    expect(screen.getByText("Discover")).toBeInTheDocument();
    expect(screen.getByText("Verification & Lab")).toBeInTheDocument();
    expect(screen.getByText("Team Infinity Matrix")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Verification & Lab/i }));
    expect(screen.getByRole("menuitem", { name: /EvalLab/i })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /FactGate Lab/i })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /System Status/i })).toBeInTheDocument();

    const themeBtn = screen.getByLabelText(/Switch to dark theme/i);
    fireEvent.click(themeBtn);
    expect(useUIStore.getState().theme).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("renders FactGateBadge distinctly and suppresses green Verified when evidence disagrees", () => {
    const { rerender } = render(<FactGateBadge status="VERIFIED" />);
    expect(screen.getByText("Facts & relevance verified")).toBeInTheDocument();

    rerender(
      <FactGateBadge
        status="VERIFIED"
        syncResult={{ ok: false, mismatchReasons: ["Response ID mismatch"] }}
      />,
    );
    expect(screen.getByText("Evidence mismatch")).toBeInTheDocument();
    expect(screen.queryByText(/verified/i)).not.toBeInTheDocument();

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
          factgate_version: "realitycheck-2.3-factgate-v2",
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

  it("detects response vs evidence mismatches in validateResponseEvidenceSync", () => {
    const mismatch = validateResponseEvidenceSync({
      conversationId: "C-1",
      activeConversationId: "C-1",
      turn: 1,
      messageId: "M-1",
      responseId: "R-1",
      userQuery: "Show in stock Wireless Earbuds under ₹2,000",
      response: {
        question_id: "Q-1",
        action: "answer",
        answer_text: "SKU-YCZ54RNA costs ₹1849.",
        cited_product_ids: ["SKU-YCZ54RNA"],
        cited_policy_sections: [],
        stated_prices: [{ product_id: "SKU-YCZ54RNA", price_inr: 1849 }],
        stated_facts: [],
        latency_ms: 15,
        tokens_in: 0,
        tokens_out: 0,
      },
      recommendedProductIds: ["SKU-YCZ54RNA"],
      supportingProductIds: [],
      verification: {
        claims_checked: 1,
        claims_verified: 1,
        claims_repaired: 0,
        claims_blocked: 0,
        invalid_citations_detected: 0,
        constraint_violations_detected: 0,
        verification_latency_ms: 0.2,
        release_status: "VERIFIED",
        passed_without_modification: true,
        degraded_action: false,
        adjustments: [],
        factgate_version: "realitycheck-2.3-factgate-v2",
        response_id: "R-1",
        claim_results: [
          {
            claim_type: "product_citation",
            product_id: "SKU-VSON1TNH",
            field: null,
            status: "VERIFIED",
            repaired: false,
            blocked: false,
            detail: "Mismatched evidence SKU",
          },
        ],
      },
    });
    expect(mismatch.ok).toBe(false);
    expect(mismatch.mismatchReasons.join(" ")).toContain("SKU-VSON1TNH");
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

  it("renders EvidenceInspector bound to turn with human-readable labels and collapsible diagnostics", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(SAMPLE_PROD), { status: 200, headers: { "Content-Type": "application/json" } }),
    );
    renderWithProviders(
      <EvidenceInspector
        selected={{
          conversationId: "C-1",
          activeConversationId: "C-1",
          turn: 1,
          messageId: "M-1",
          questionId: "Q-1",
          responseId: "R-1",
          userQuery: "Tell me about SKU-JRA5EIMA",
          recommendedProductIds: [],
          supportingProductIds: ["SKU-JRA5EIMA"],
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
              factgate_version: "realitycheck-2.3-factgate-v2",
              response_id: "R-1",
            },
          },
        }}
      />,
    );
    expect(screen.getByText("Facts & relevance verified")).toBeInTheDocument();
    expect(screen.getByText(/Turn 1/)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Battery life")).toBeInTheDocument();
      expect(screen.getByText("12 hrs")).toBeInTheDocument();
    });
    expect(screen.getByText("3 / 3")).toBeInTheDocument();
    expect(screen.getByText("SKU-JRA5EIMA.warranty_months")).toBeInTheDocument();
  });

  it("keeps EvidenceInspector closed by default and ignores stale delayed fetches on rapid conversation switching", async () => {
    let resolveConvA!: (r: Response) => void;
    const convAPromise = new Promise<Response>((res) => {
      resolveConvA = res;
    });

    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/conversations/C-A/messages")) {
        return convAPromise;
      }
      if (url.includes("/conversations/C-B/messages")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              conversation_id: "C-B",
              total_turns: 1,
              messages: [
                {
                  turn: 1,
                  message_id: "M-B1",
                  question_id: "Q-B1",
                  response_id: "R-B1",
                  user_query: "Is shipping free for ₹499?",
                  action: "answer",
                  answer_text: "Per Policy 2.1, standard shipping fee applies under ₹999.",
                  cited_product_ids: [],
                  recommended_product_ids: [],
                  supporting_product_ids: [],
                  cited_policy_sections: ["2.1"],
                  stated_prices: [],
                  stated_facts: [],
                  reason_code: "POLICY_EXACT",
                  latency_ms: 12.1,
                  tokens_in: 0,
                  tokens_out: 0,
                  verification: {
                    claims_checked: 1,
                    claims_verified: 1,
                    claims_repaired: 0,
                    claims_blocked: 0,
                    invalid_citations_detected: 0,
                    constraint_violations_detected: 0,
                    verification_latency_ms: 0.3,
                    release_status: "VERIFIED",
                    passed_without_modification: true,
                    degraded_action: false,
                    facts_verified: true,
                    relevance_verified: true,
                    policy_verified: true,
                    comparison_verified: true,
                    verification_scope: "full",
                    adjustments: [],
                    claim_results: [],
                    factgate_version: "realitycheck-2.3-factgate-v2",
                    response_id: "R-B1",
                  },
                },
              ],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify(SAMPLE_PROD), { status: 200 }));
    });

    useUIStore.setState({
      sessions: [
        { conversationId: "C-B", sessionToken: "TB", title: "Shipping question", updatedAt: "2026-12-17T00:00:00Z" },
        { conversationId: "C-A", sessionToken: "TA", title: "Earbuds", updatedAt: "2026-12-17T00:00:00Z" },
      ],
      activeConversationId: "C-A",
      inspectorOpen: false,
    });

    renderWithProviders(<AssistantPage />, ["/assistant"]);

    // Switch rapidly to C-B BEFORE delayed C-A fetch resolves
    fireEvent.click(screen.getByRole("button", { name: "Shipping question" }));

    await waitFor(() => {
      expect(screen.getByText(/standard shipping fee applies/i)).toBeInTheDocument();
    });
    expect(useUIStore.getState().inspectorOpen).toBe(false);

    // Delayed C-A response arrives late -> MUST NOT overwrite C-B's UI
    await act(async () => {
      resolveConvA(
        new Response(
          JSON.stringify({
            conversation_id: "C-A",
            total_turns: 1,
            messages: [
              {
                turn: 1,
                message_id: "M-A1",
                question_id: "Q-A1",
                response_id: "R-A1",
                user_query: "Old delayed earbuds query",
                action: "answer",
                answer_text: "SKU-YCZ54RNA stale response",
                cited_product_ids: ["SKU-YCZ54RNA"],
                cited_policy_sections: [],
                stated_prices: [],
                stated_facts: [],
                reason_code: "SEARCH",
                latency_ms: 10,
                tokens_in: 0,
                tokens_out: 0,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    });

    expect(screen.queryByText(/Old delayed earbuds query/)).not.toBeInTheDocument();
    expect(screen.getByText(/standard shipping fee applies/i)).toBeInTheDocument();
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

    rerender(<ProgressiveMarkdown text={verifiedText} animate={true} speed="instant" />);
    expect(screen.getByText("SKU-JRA5EIMA")).toBeInTheDocument();
    expect(screen.getByText(/₹549/)).toBeInTheDocument();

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
    expect(onComplete).not.toHaveBeenCalled();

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

  it("renders conversational replies cleanly without factual verification badges or stale inspector citations", () => {
    const { rerender } = render(
      <FactGateBadge
        status="NOT_APPLICABLE"
        verification={{
          claims_checked: 0,
          claims_verified: 0,
          claims_repaired: 0,
          claims_blocked: 0,
          invalid_citations_detected: 0,
          constraint_violations_detected: 0,
          verification_latency_ms: 0.05,
          release_status: "NOT_APPLICABLE",
          passed_without_modification: true,
          degraded_action: false,
          facts_verified: false,
          relevance_verified: true,
          verification_scope: "conversational",
          adjustments: [],
          claim_results: [],
          factgate_version: "realitycheck-2.3-factgate-v2",
        }}
      />,
    );
    expect(screen.getByText("Conversational · No facts cited")).toBeInTheDocument();
    expect(screen.queryByText(/Facts verified/i)).not.toBeInTheDocument();

    rerender(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <EvidenceInspector
            selected={{
              conversationId: "C-CONV",
              activeConversationId: "C-CONV",
              turn: 2,
              messageId: "M-CONV2",
              questionId: "Q-CONV2",
              responseId: "R-CONV2",
              userQuery: "hi",
              recommendedProductIds: [],
              supportingProductIds: [],
              response: {
                question_id: "Q-CONV2",
                action: "answer",
                answer_text: "Hello! How can I help you explore the Saffron Retail catalogue today?",
                cited_product_ids: [],
                cited_policy_sections: [],
                stated_prices: [],
                stated_facts: [],
                latency_ms: 1.2,
                tokens_in: 0,
                tokens_out: 0,
              },
              verification: {
                claims_checked: 0,
                claims_verified: 0,
                claims_repaired: 0,
                claims_blocked: 0,
                invalid_citations_detected: 0,
                constraint_violations_detected: 0,
                verification_latency_ms: 0.05,
                release_status: "NOT_APPLICABLE",
                passed_without_modification: true,
                degraded_action: false,
                facts_verified: false,
                relevance_verified: true,
                verification_scope: "conversational",
                adjustments: [],
                claim_results: [],
                factgate_version: "realitycheck-2.3-factgate-v2",
                response_id: "R-CONV2",
              },
            }}
          />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText("Conversational interaction — no catalogue or policy facts cited.")).toBeInTheDocument();
    expect(screen.queryByText(/Facts: Unverified/i)).not.toBeInTheDocument();
  });

  it("renders custom BrandLogo shield-checkmark cleanly in official default mode without sandbox clutter", () => {
    const qc = new QueryClient();
    const { container } = render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <Layout />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText("RealityCheck")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Admin Portal/i })).toHaveAttribute("href", "/admin");
    expect(screen.queryByText(/Sandbox Mode/i)).not.toBeInTheDocument();
    const logoRender = render(<BrandLogo className="h-4 w-4" />);
    expect(logoRender.container.querySelectorAll("svg path").length).toBe(2);
    expect(container.querySelectorAll("header svg path").length).toBeGreaterThanOrEqual(2);
  });

  it("dynamically resolves local SVG illustrations across all 10 official categories with fallback", () => {
    const officialCategories = [
      "Apparel",
      "Bags & Luggage",
      "Beauty & Personal Care",
      "Electronics Accessories",
      "Footwear",
      "Home & Kitchen",
      "Small Appliances",
      "Sports & Fitness",
      "Stationery & Office",
      "Toys & Games",
    ];
    for (const cat of officialCategories) {
      const res = resolveIllustrationAsset(cat);
      expect(res.matchedLevel).toBe("category");
      expect(res.primary).toMatch(/^\/illustrations\/categories\/[a-z0-9-]+\.svg$/);
    }

    const sub = resolveIllustrationAsset("Electronics Accessories", "Wireless Earbuds");
    expect(sub.matchedLevel).toBe("subcategory");
    expect(sub.primary).toBe("/illustrations/subcategories/wireless-earbuds.svg");
    expect(sub.categoryFallback).toBe("/illustrations/categories/electronics-accessories.svg");

    const unk = resolveIllustrationAsset("Unmapped Category");
    expect(unk.matchedLevel).toBe("fallback");
    expect(unk.primary).toBe("/illustrations/categories/default.svg");
  });

  it("renders lazy-loaded representative illustration with clear label and graceful error fallback", () => {
    render(
      <CategoryIllustration
        category="Electronics Accessories"
        subCategory="Wireless Earbuds"
        variant="card"
      />,
    );
    const img = screen.getByRole("img");
    expect(img).toHaveAttribute("loading", "lazy");
    expect(img).toHaveAttribute("width", "160");
    expect(img).toHaveAttribute("height", "112");
    expect(img).toHaveAttribute("src", "/illustrations/subcategories/wireless-earbuds.svg");
    expect(screen.getByText("Representative illustration")).toBeInTheDocument();

    // Error cascade: subcategory -> category -> default -> inline SVG
    fireEvent.error(img);
    expect(img).toHaveAttribute("src", "/illustrations/categories/electronics-accessories.svg");
    fireEvent.error(img);
    expect(img).toHaveAttribute("src", "/illustrations/categories/default.svg");
    fireEvent.error(img);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("renders contextual Request this product feedback flow and handles backend failures gracefully", async () => {
    const savedItems: Array<{ feedback_id: string; message_id: string }> = [];
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Database unavailable" }), { status: 503 }),
    );

    render(
      <MessageFeedbackBar
        conversationId="C-FBTEST1"
        sessionToken="tok-1"
        messageId="M-FB1"
        questionId="Q-FB1"
        userQuery="keychain"
        action="refuse"
        answerExcerpt="Sorry, I couldn't find any keychain..."
        reasonCode="UNSUPPORTED_CATEGORY"
        citedProductIds={[]}
        citedPolicySections={[]}
        absentProductTerm="keychain"
        existingFeedback={null}
        onFeedbackSaved={(it) => savedItems.push(it)}
      />,
    );

    const reqBtn = screen.getByRole("button", { name: /Request this product/i });
    fireEvent.click(reqBtn);
    expect(screen.getByDisplayValue("keychain")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Submit Product Request/i }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/Could not save feedback/i);
    });
    expect(savedItems.length).toBe(0);

    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          persisted: true,
          feedback: {
            feedback_id: "FB-1001",
            conversation_id: "C-FBTEST1",
            message_id: "M-FB1",
            question_id: "Q-FB1",
            user_query: "keychain",
            assistant_action: "refuse",
            assistant_answer_excerpt: "Sorry, I couldn't find any keychain...",
            reason_code: "UNSUPPORTED_CATEGORY",
            cited_product_ids: [],
            cited_policy_sections: [],
            sentiment: "negative",
            category: "missing_product",
            requested_product_term: "keychain",
            comment: null,
            status: "Pending",
            admin_notes: null,
            reviewed_by: null,
            created_at_utc: "2026-12-18T10:00:00Z",
            updated_at_utc: "2026-12-18T10:00:00Z",
          },
        }),
        { status: 201 },
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /Submit Product Request/i }));
    await waitFor(() => {
      expect(savedItems.length).toBe(1);
    });
  });
});
