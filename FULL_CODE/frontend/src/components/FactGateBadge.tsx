import { AlertTriangle, CheckCircle2, HelpCircle, ShieldAlert, Wrench } from "lucide-react";
import type { VerificationDiagnostics, VerificationStatus } from "@/api/types";

interface Props {
  status?: VerificationStatus | "UNAVAILABLE";
  verification?: VerificationDiagnostics | null;
  compact?: boolean;
}

export function FactGateBadge({ status, verification, compact = false }: Props) {
  const effectiveStatus = verification?.release_status ?? status;

  if (!effectiveStatus || effectiveStatus === "UNAVAILABLE") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 text-xs font-medium text-[var(--text-secondary)]">
        <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
        Verification unavailable
      </span>
    );
  }

  if (effectiveStatus === "VERIFIED") {
    const factsOk = verification?.facts_verified !== false;
    const relevanceOk = verification?.relevance_verified !== false;
    const policyOk = verification?.policy_verified !== false;
    const compOk = verification?.comparison_verified !== false;

    if (!factsOk) {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-0.5 text-xs font-medium text-[var(--danger)]">
          <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
          Unverified facts
        </span>
      );
    }

    if (!relevanceOk || !policyOk || !compOk) {
      return (
        <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2 py-0.5 text-xs font-medium text-[var(--warning)]">
          <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
          {compact ? "Facts only (relevance unverified)" : "Facts verified · Relevance unverified"}
        </span>
      );
    }

    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--verified)]/25 bg-[var(--verified-bg)] px-2 py-0.5 text-xs font-medium text-[var(--verified)]">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        {compact ? "Verified" : "Facts & relevance verified"}
      </span>
    );
  }

  if (effectiveStatus === "REPAIRED") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2 py-0.5 text-xs font-medium text-[var(--warning)]">
        <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
        Repaired by FactGate
      </span>
    );
  }

  if (effectiveStatus === "UNSUPPORTED") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2 py-0.5 text-xs font-medium text-[var(--warning)]">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        Unsupported claim
      </span>
    );
  }

  return (
    <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2 py-0.5 text-xs font-medium text-[var(--danger)]">
      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
      {effectiveStatus === "BLOCKED" ? "Blocked" : effectiveStatus.replace(/_/g, " ")}
    </span>
  );
}
