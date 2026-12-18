import type { SubmissionRecord, VerificationDiagnostics } from "@/api/types";

const SKU_IN_TEXT_RE = /\b(SKU-[A-Z0-9]{4,16})\b/g;

export interface EvidenceBoundContext {
  conversationId: string;
  activeConversationId?: string | null;
  turn: number;
  messageId: string;
  responseId: string;
  userQuery: string;
  response: SubmissionRecord;
  recommendedProductIds: string[];
  supportingProductIds: string[];
  verification?: VerificationDiagnostics | null;
  activeCitation?: { kind: "product" | "policy"; id: string } | null;
}

export interface EvidenceSyncResult {
  ok: boolean;
  mismatchReasons: string[];
}

/**
 * Verifies strict consistency between a chat message's rendered prose/citations
 * and its bound Evidence Inspector / FactGate verification payload.
 * When any mismatch is detected, the UI MUST suppress all green Verified indicators.
 */
export function validateResponseEvidenceSync(ctx: EvidenceBoundContext): EvidenceSyncResult {
  const reasons: string[] = [];
  const { response, verification } = ctx;

  if (ctx.activeConversationId && ctx.conversationId !== ctx.activeConversationId) {
    reasons.push(
      `Conversation mismatch (${ctx.conversationId} != active ${ctx.activeConversationId}).`,
    );
  }

  if (verification?.response_id && ctx.responseId && verification.response_id !== ctx.responseId) {
    reasons.push(
      `Response ID mismatch (message=${ctx.responseId}, verification=${verification.response_id}).`,
    );
  }

  const citedSet = new Set(response.cited_product_ids);
  const policySet = new Set(response.cited_policy_sections);

  if (response.action !== "refuse") {
    const renderedSkus = Array.from(new Set(response.answer_text.match(SKU_IN_TEXT_RE) ?? []));
    const strayRendered = renderedSkus.filter((sku) => !citedSet.has(sku));
    if (strayRendered.length > 0) {
      reasons.push(`Answer text mentions uncited SKU(s): ${strayRendered.join(", ")}.`);
    }
  }

  const combinedRoleIds = [...ctx.recommendedProductIds, ...ctx.supportingProductIds];
  if (combinedRoleIds.length > 0) {
    const roleSet = new Set(combinedRoleIds);
    const missingFromRoles = response.cited_product_ids.filter((id) => !roleSet.has(id));
    const extraInRoles = combinedRoleIds.filter((id) => !citedSet.has(id));
    if (missingFromRoles.length > 0 || extraInRoles.length > 0) {
      reasons.push("Recommended/supporting citation roles disagree with cited_product_ids.");
    }
  }

  if (verification && response.action !== "refuse") {
    const verifiedClaimSkus = Array.from(
      new Set(
        verification.claim_results
          .filter((c) => c.product_id && c.status === "VERIFIED" && !c.blocked)
          .map((c) => c.product_id as string),
      ),
    );
    const orphanClaimSkus = verifiedClaimSkus.filter((sku) => !citedSet.has(sku));
    if (orphanClaimSkus.length > 0) {
      reasons.push(`Evidence claims verify different SKU(s): ${orphanClaimSkus.join(", ")}.`);
    }
  }

  if (ctx.activeCitation) {
    if (ctx.activeCitation.kind === "product" && !citedSet.has(ctx.activeCitation.id)) {
      reasons.push(`Selected product citation ${ctx.activeCitation.id} does not belong to this message.`);
    }
    if (ctx.activeCitation.kind === "policy" && !policySet.has(ctx.activeCitation.id)) {
      reasons.push(`Selected policy citation ${ctx.activeCitation.id} does not belong to this message.`);
    }
  }

  return {
    ok: reasons.length === 0,
    mismatchReasons: reasons,
  };
}
