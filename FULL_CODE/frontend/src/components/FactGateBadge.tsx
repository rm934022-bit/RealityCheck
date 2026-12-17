import { motion } from "motion/react";
import { AlertTriangle, CheckCircle2, HelpCircle, MessageSquare, ShieldAlert, Wrench } from "lucide-react";
import type { VerificationDiagnostics, VerificationStatus } from "@/api/types";
import type { EvidenceSyncResult } from "@/lib/evidenceSync";
import { MOTION_DURATIONS, MOTION_EASE } from "@/lib/motion";

interface Props {
  status?: VerificationStatus | "UNAVAILABLE";
  verification?: VerificationDiagnostics | null;
  syncResult?: EvidenceSyncResult | null;
  compact?: boolean;
}

export function FactGateBadge({ status, verification, syncResult, compact = false }: Props) {
  // Priority 1: never display green Verified when response & evidence disagree
  if (syncResult && !syncResult.ok) {
    return (
      <motion.span
        initial={{ opacity: 0, y: 2 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
        className="inline-flex items-center gap-1.5 rounded-md border border-[var(--danger)]/35 bg-[var(--danger-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--danger)]"
        title={syncResult.mismatchReasons.join(" ")}
      >
        <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
        Evidence mismatch
      </motion.span>
    );
  }

  const effectiveStatus = verification?.release_status ?? status;

  if (!effectiveStatus || effectiveStatus === "UNAVAILABLE") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-secondary)]">
        <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
        Verification unavailable
      </span>
    );
  }

  if (effectiveStatus === "NOT_APPLICABLE" || verification?.verification_scope === "conversational") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-secondary)]">
        <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
        {compact ? "Conversational" : "Conversational · No facts cited"}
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
        <motion.span
          initial={{ opacity: 0, y: 2 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--danger)]"
        >
          <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
          Unverified facts
        </motion.span>
      );
    }

    if (!relevanceOk || !policyOk || !compOk) {
      return (
        <motion.span
          initial={{ opacity: 0, y: 2 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
          className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--warning)]"
        >
          <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
          {compact ? "Facts only · Unverified intent" : "Facts verified · Relevance unverified"}
        </motion.span>
      );
    }

    return (
      <motion.span
        initial={{ opacity: 0, scale: 0.98 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
        className="inline-flex items-center gap-1.5 rounded-md border border-[var(--verified)]/25 bg-[var(--verified-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--verified)]"
      >
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        {compact ? "Facts verified" : "Facts & relevance verified"}
      </motion.span>
    );
  }

  if (effectiveStatus === "REPAIRED") {
    return (
      <motion.span
        initial={{ opacity: 0, y: 2 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
        className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--warning)]"
      >
        <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
        Repaired by FactGate
      </motion.span>
    );
  }

  if (effectiveStatus === "UNSUPPORTED") {
    const scopeLabel =
      verification?.verification_scope === "insufficient_evidence"
        ? compact
          ? "Clarification"
          : "Clarification · No facts verified"
        : verification?.verification_scope === "partial_unverified_intent"
          ? "Partial · Intent unverified"
          : "Unsupported claim";
    return (
      <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)]/30 bg-[var(--warning-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--warning)]">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        {scopeLabel}
      </span>
    );
  }

  return (
    <motion.span
      initial={{ opacity: 0, y: 2 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
      className="inline-flex items-center gap-1.5 rounded-md border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--danger)]"
    >
      <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
      {effectiveStatus === "BLOCKED" ? "Blocked" : effectiveStatus.replace(/_/g, " ")}
    </motion.span>
  );
}
