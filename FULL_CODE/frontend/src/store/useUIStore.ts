import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface SavedSession {
  conversationId: string;
  sessionToken: string;
  title: string;
  updatedAt: string;
}

interface UIState {
  theme: "light" | "dark";
  toggleTheme: () => void;
  setTheme: (theme: "light" | "dark") => void;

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
  removeSession: (conversationId: string) => void;
  setActiveConversationId: (conversationId: string | null) => void;
}

export const useUIStore = create<UIState>()(
  persist(
    (set) => ({
      theme: "light",
      toggleTheme: () => set((s) => ({ theme: s.theme === "light" ? "dark" : "light" })),
      setTheme: (theme) => set({ theme }),

      sidebarOpen: true,
      setSidebarOpen: (sidebarOpen) => set({ sidebarOpen }),

      inspectorOpen: true,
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
      removeSession: (conversationId) =>
        set((s) => {
          const remaining = s.sessions.filter((x) => x.conversationId !== conversationId);
          const nextActive =
            s.activeConversationId === conversationId ? (remaining[0]?.conversationId ?? null) : s.activeConversationId;
          return { sessions: remaining, activeConversationId: nextActive };
        }),
      setActiveConversationId: (activeConversationId) => set({ activeConversationId }),
    }),
    {
      name: "realitycheck-ui-v1",
      partialize: (s) => ({
        theme: s.theme,
        compareIds: s.compareIds,
        sessions: s.sessions,
        activeConversationId: s.activeConversationId,
      }),
    },
  ),
);
