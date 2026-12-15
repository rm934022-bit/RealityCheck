import { memo, useEffect, useMemo, useRef, useState } from "react";
import { usePrefersReducedMotion } from "@/lib/motion";
import type { ResponseSpeed } from "@/store/useUIStore";

interface ProgressiveMarkdownProps {
  text: string;
  animate: boolean;
  speed: ResponseSpeed;
  revealedComplete?: boolean;
  paused?: boolean;
  onRevealComplete?: () => void;
  onRevealProgress?: () => void;
}

const TOKEN_SPAN_RE = /(\*\*[^*]+\*\*|\bSKU-[A-Z0-9]{4,16}\b|`[^`]+`)/g;

const InlineFormattedText = memo(function InlineFormattedText({ content }: { content: string }) {
  const parts = useMemo(() => content.split(TOKEN_SPAN_RE), [content]);
  return (
    <>
      {parts.map((part, idx) => {
        if (!part) return null;
        if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
          return (
            <strong key={idx} className="font-semibold text-[var(--text-primary)]">
              {part.slice(2, -2)}
            </strong>
          );
        }
        if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
          return (
            <code
              key={idx}
              className="rounded bg-[var(--bg-secondary)] px-1 py-0.5 font-mono-code text-[12px] text-[var(--text-primary)]"
            >
              {part.slice(1, -1)}
            </code>
          );
        }
        if (/^SKU-[A-Z0-9]{4,16}$/.test(part)) {
          return (
            <span key={idx} className="font-mono-code text-[12px] font-medium text-[var(--accent)]">
              {part}
            </span>
          );
        }
        return <span key={idx}>{part}</span>;
      })}
    </>
  );
});

const MarkdownBlock = memo(function MarkdownBlock({
  block,
  showCursor,
}: {
  block: string;
  showCursor: boolean;
}) {
  const lines = block.split("\n");
  const isBulletBlock = lines.every((ln) => ln.trim().startsWith("- ") || ln.trim() === "");

  if (isBulletBlock) {
    const bulletLines = lines.filter((ln) => ln.trim().startsWith("- "));
    return (
      <ul className="space-y-1.5 pl-4 text-sm leading-relaxed text-[var(--text-primary)] list-disc">
        {bulletLines.map((ln, i) => {
          const body = ln.trim().slice(2);
          const isLast = i === bulletLines.length - 1;
          return (
            <li key={i} className="leading-relaxed">
              <InlineFormattedText content={body} />
              {showCursor && isLast && (
                <span
                  aria-hidden="true"
                  className="rc-cursor ml-0.5 inline-block h-3.5 w-[2px] translate-y-[2px] bg-[var(--accent)]"
                />
              )}
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-[var(--text-primary)]">
      {lines.map((ln, i) => {
        const trimmed = ln.trim();
        const isLast = i === lines.length - 1;
        const cursor = showCursor && isLast ? (
          <span
            aria-hidden="true"
            className="rc-cursor ml-0.5 inline-block h-3.5 w-[2px] translate-y-[2px] bg-[var(--accent)]"
          />
        ) : null;

        if (!trimmed) return <div key={i} className="h-1" />;
        if (trimmed.startsWith("### ")) {
          return (
            <h4 key={i} className="font-display text-sm font-semibold text-[var(--text-primary)] pt-1">
              <InlineFormattedText content={trimmed.slice(4)} />
              {cursor}
            </h4>
          );
        }
        if (trimmed.startsWith("## ")) {
          return (
            <h3 key={i} className="font-display text-base font-semibold text-[var(--text-primary)] pt-1">
              <InlineFormattedText content={trimmed.slice(3)} />
              {cursor}
            </h3>
          );
        }
        if (trimmed.startsWith("- ")) {
          return (
            <div key={i} className="flex gap-2 pl-1">
              <span aria-hidden="true" className="text-[var(--accent)]">
                •
              </span>
              <span className="flex-1">
                <InlineFormattedText content={trimmed.slice(2)} />
                {cursor}
              </span>
            </div>
          );
        }
        return (
          <p key={i}>
            <InlineFormattedText content={ln} />
            {cursor}
          </p>
        );
      })}
    </div>
  );
});

function snapToWordBoundary(text: string, targetIdx: number): number {
  if (targetIdx >= text.length) return text.length;
  // Snap forward gently to word/space boundary within 10 chars so SKU IDs & numbers appear smoothly
  for (let i = targetIdx; i < Math.min(text.length, targetIdx + 10); i++) {
    const ch = text[i];
    if (ch === " " || ch === "\n" || ch === "," || ch === "." || ch === ";") {
      return i + 1;
    }
  }
  return targetIdx;
}

export function ProgressiveMarkdown({
  text,
  animate,
  speed,
  revealedComplete = false,
  paused = false,
  onRevealComplete,
  onRevealProgress,
}: ProgressiveMarkdownProps) {
  const reducedMotion = usePrefersReducedMotion();
  const shouldBeInstant = !animate || revealedComplete || speed === "instant" || reducedMotion;

  const [visibleCount, setVisibleCount] = useState<number>(() =>
    shouldBeInstant ? text.length : Math.min(text.length, 16),
  );
  const completedRef = useRef<boolean>(shouldBeInstant);

  useEffect(() => {
    if (shouldBeInstant) {
      setVisibleCount(text.length);
      if (!completedRef.current) {
        completedRef.current = true;
        onRevealComplete?.();
      }
      return;
    }
    if (paused) {
      return;
    }

    let rafId = 0;
    let lastTs = performance.now();
    let floatCount = visibleCount;

    const totalLen = text.length;
    // Adaptive CPS: Normal starts ~80 cps, accelerates cleanly on long replies; Fast starts ~200 cps
    const baseCps = speed === "fast" ? 210 : 85;
    const lenFactor = totalLen > 450 ? 2.4 : totalLen > 240 ? 1.65 : 1.0;
    const cps = baseCps * lenFactor;

    const tick = (now: number) => {
      const dtSec = Math.min(0.06, Math.max(0.004, (now - lastTs) / 1000));
      lastTs = now;
      floatCount += cps * dtSec;
      const nextIdx = snapToWordBoundary(text, Math.min(totalLen, Math.floor(floatCount)));
      setVisibleCount((prev) => (nextIdx > prev ? nextIdx : prev));
      onRevealProgress?.();

      if (nextIdx >= totalLen) {
        if (!completedRef.current) {
          completedRef.current = true;
          onRevealComplete?.();
        }
        return;
      }
      rafId = window.requestAnimationFrame(tick);
    };

    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [text, shouldBeInstant, speed, paused]);

  const shownText = shouldBeInstant ? text : text.slice(0, visibleCount);
  const isActivelyStreaming = !shouldBeInstant && !paused && visibleCount < text.length;

  // Split into double-newline blocks so already-completed blocks stay memoized
  const blocks = useMemo(() => shownText.split(/\n{2,}/), [shownText]);

  return (
    <div className="space-y-2.5">
      {blocks.map((blk, i) => (
        <MarkdownBlock
          key={i}
          block={blk}
          showCursor={isActivelyStreaming && i === blocks.length - 1}
        />
      ))}
    </div>
  );
}
