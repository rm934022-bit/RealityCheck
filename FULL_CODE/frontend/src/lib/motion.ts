import type { Transition, Variants } from "motion/react";

/** Restrained cubic-bezier ease inspired by Material-Minimalism (no bouncy springs). */
export const MOTION_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];

export const MOTION_DURATIONS = {
  micro: 0.14,
  message: 0.20,
  dropdown: 0.15,
  card: 0.22,
  panel: 0.25,
  page: 0.20,
} as const;

export const cardStaggerContainer: Variants = {
  hidden: { opacity: 0 },
  visible: {
    opacity: 1,
    transition: {
      staggerChildren: 0.05,
      delayChildren: 0.02,
    },
  },
};

export const cardStaggerItem: Variants = {
  hidden: { opacity: 0, y: 8 },
  visible: {
    opacity: 1,
    y: 0,
    transition: {
      duration: MOTION_DURATIONS.card,
      ease: MOTION_EASE,
    },
  },
};

export const messageEntrance: Variants = {
  hidden: { opacity: 0, y: 8 },
  visible: {
    opacity: 1,
    y: 0,
    transition: {
      duration: MOTION_DURATIONS.message,
      ease: MOTION_EASE,
    },
  },
};

export const panelSlideRight: Variants = {
  hidden: { opacity: 0, x: 18 },
  visible: {
    opacity: 1,
    x: 0,
    transition: { duration: MOTION_DURATIONS.panel, ease: MOTION_EASE },
  },
  exit: {
    opacity: 0,
    x: 18,
    transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASE },
  },
};

export const sheetSlideUp: Variants = {
  hidden: { opacity: 0, y: 28 },
  visible: {
    opacity: 1,
    y: 0,
    transition: { duration: MOTION_DURATIONS.panel, ease: MOTION_EASE },
  },
  exit: {
    opacity: 0,
    y: 28,
    transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASE },
  },
};

export const dropdownReveal: Variants = {
  hidden: { opacity: 0, y: -4, scale: 0.99 },
  visible: {
    opacity: 1,
    y: 0,
    scale: 1,
    transition: { duration: MOTION_DURATIONS.dropdown, ease: MOTION_EASE },
  },
  exit: {
    opacity: 0,
    y: -4,
    scale: 0.99,
    transition: { duration: MOTION_DURATIONS.micro, ease: MOTION_EASE },
  },
};

export const pageTransition: Transition = {
  duration: MOTION_DURATIONS.page,
  ease: MOTION_EASE,
};

export function usePrefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
