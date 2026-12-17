import { create } from "zustand";
import { persist } from "zustand/middleware";

export type CatalogueMode = "official" | "sandbox";

export interface SavedSession {
  conversationId: string;
  sessionToken: string;
  title: string;
  updatedAt: string;
  catalogueMode?: CatalogueMode;
}

export type ResponseSpeed = "normal" | "fast" | "instant";

export interface ToastNotice {
  id: number;
  message: string;
  tone: "info" | "success" | "warning";
}

interface UIState {
  theme: "light" | "dark";
  toggleTheme: () => void;
  setTheme: (theme: "light" | "dark") => void;

  catalogueMode: CatalogueMode;
  setCatalogueMode: (mode: CatalogueMode) => void;

  adminToken: string | null;
  setAdminToken: (token: string | null) => void;

  responseSpeed: ResponseSpeed;
  setResponseSpeed: (speed: ResponseSpeed) => void;

  toast: ToastNotice | null;
  showToast: (message: string, tone?: ToastNotice["tone"]) => void;
  clearToast: () => void;

  sidebarOpen: boolean;
  setSidebarOpen: (open: boolean) => void;

  inspectorOpen: boolean;
  setInspectorOpen: (open: boolean) => void;

  compareIds: string[];
  addCompareId: (id: string) => void;
  removeCompareId: (id: string) => void;
  clearCompareIds: () => void;

  sessions: SavedSession[];
  activeConversationId: string | null;
  upsertSession: (session: SavedSession) => void;
  renameSession: (conversationId: string, title: string) => void;
  removeSession: (conversationId: string) => void;
  clearSandboxSessions: () => void;
  setActiveConversationId: (conversationId: string | null) => void;
}

export const useUIStore = create<UIState>()(
  persist(
    (set) => ({
      theme: "light",
      toggleTheme: () => set((s) => ({ theme: s.theme === "light" ? "dark" : "light" })),
      setTheme: (theme) => set({ theme }),

      catalogueMode: "official",
      setCatalogueMode: (catalogueMode) =>
        set((s) => ({
          catalogueMode,
          activeConversationId:
            s.activeConversationId &&
            (s.sessions.find((x) => x.conversationId === s.activeConversationId)?.catalogueMode ?? "official") ===
              catalogueMode
              ? s.activeConversationId
              : null,
        })),

      adminToken: null,
      setAdminToken: (adminToken) => set({ adminToken }),

      responseSpeed: "normal",
      setResponseSpeed: (responseSpeed) => set({ responseSpeed }),

      toast: null,
      showToast: (message, tone = "info") => set({ toast: { id: Date.now(), message, tone } }),
      clearToast: () => set({ toast: null }),

      sidebarOpen: true,
      setSidebarOpen: (sidebarOpen) => set({ sidebarOpen }),

      // Evidence Inspector closed by default (Phase 4 requirement) until user opens "View Evidence"
      inspectorOpen: false,
      setInspectorOpen: (inspectorOpen) => set({ inspectorOpen }),

      compareIds: [],
      addCompareId: (id) =>
        set((s) => {
          if (s.compareIds.includes(id) || s.compareIds.length >= 4) return s;
          return { compareIds: [...s.compareIds, id] };
        }),
      removeCompareId: (id) =>
        set((s) => ({ compareIds: s.compareIds.filter((x) => x !== id) })),
      clearCompareIds: () => set({ compareIds: [] }),

      sessions: [],
      activeConversationId: null,
      upsertSession: (session) =>
        set((s) => {
          const rest = s.sessions.filter((x) => x.conversationId !== session.conversationId);
          return {
            sessions: [session, ...rest].slice(0, 30),
            activeConversationId: session.conversationId,
          };
        }),
      renameSession: (conversationId, title) =>
        set((s) => ({
          sessions: s.sessions.map((x) =>
            x.conversationId === conversationId ? { ...x, title: title.trim() || x.title } : x,
          ),
        })),
      removeSession: (conversationId) =>
        set((s) => {
          const remaining = s.sessions.filter((x) => x.conversationId !== conversationId);
          const nextActive =
            s.activeConversationId === conversationId ? (remaining[0]?.conversationId ?? null) : s.activeConversationId;
          return { sessions: remaining, activeConversationId: nextActive };
        }),
      clearSandboxSessions: () =>
        set((s) => {
          const remaining = s.sessions.filter((x) => (x.catalogueMode ?? "official") !== "sandbox");
          const activeWasSandbox =
            s.activeConversationId !== null &&
            (s.sessions.find((x) => x.conversationId === s.activeConversationId)?.catalogueMode ?? "official") ===
              "sandbox";
          return {
            sessions: remaining,
            activeConversationId: activeWasSandbox ? null : s.activeConversationId,
          };
        }),
      setActiveConversationId: (activeConversationId) => set({ activeConversationId }),
    }),
    {
      name: "realitycheck-ui-v1",
      partialize: (s) => ({
        theme: s.theme,
        catalogueMode: s.catalogueMode,
        responseSpeed: s.responseSpeed,
        compareIds: s.compareIds,
        sessions: s.sessions,
        activeConversationId: s.activeConversationId,
      }),
    },
  ),
);
