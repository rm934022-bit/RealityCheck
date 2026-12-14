import { AlertTriangle, CheckCircle2, HelpCircle, ShieldAlert, Wrench } from "lucide-react";
import type { VerificationStatus } from "@/api/types";

interface Props {
  status?: VerificationStatus | "UNAVAILABLE";
  compact?: boolean;
}

export function FactGateBadge({ status, compact = false }: Props) {
  if (!status || status === "UNAVAILABLE") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 text-xs font-medium text-[var(--text-secondary)]">
        <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
        Verification unavailable
      </span>
    );
  }

  if (status === "VERIFIED") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--verified)]/25 bg-[var(--verified-bg)] px-2 py-0.5 text-xs font-medium text-[var(--verified)]">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        {compact ? "Verified" : "Catalogue verified"}
      </span>
    );
  }

  if (status === "REPAIRED") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2 py-0.5 text-xs font-medium text-[var(--warning)]">
        <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
        Repaired by FactGate
      </span>
    );
  }

  if (status === "UNSUPPORTED") {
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
      {status === "BLOCKED" ? "Blocked" : status.replace(/_/g, " ")}
    </span>
  );
}
