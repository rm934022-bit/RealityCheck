import { useEffect } from "react";
import { AnimatePresence, motion } from "motion/react";
import { CheckCircle2, Info, AlertTriangle, X } from "lucide-react";
import { MOTION_DURATIONS, MOTION_EASE } from "@/lib/motion";
import { useUIStore } from "@/store/useUIStore";

export function ToastHost() {
  const { toast, clearToast } = useUIStore();

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => clearToast(), 2400);
    return () => window.clearTimeout(t);
  }, [toast, clearToast]);

  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex max-w-sm flex-col gap-2" aria-live="polite">
      <AnimatePresence>
        {toast && (
          <motion.div
            key={toast.id}
            initial={{ opacity: 0, y: 10, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.98 }}
            transition={{ duration: MOTION_DURATIONS.message, ease: MOTION_EASE }}
            role="status"
            className="pointer-events-auto flex items-center gap-2.5 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] px-3.5 py-2.5 text-xs text-[var(--text-primary)] shadow-md"
          >
            {toast.tone === "success" ? (
              <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--verified)]" aria-hidden="true" />
            ) : toast.tone === "warning" ? (
              <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--warning)]" aria-hidden="true" />
            ) : (
              <Info className="h-4 w-4 shrink-0 text-[var(--accent)]" aria-hidden="true" />
            )}
            <span className="font-medium">{toast.message}</span>
            <button
              type="button"
              onClick={clearToast}
              aria-label="Dismiss notification"
              className="ml-1 rounded p-0.5 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
