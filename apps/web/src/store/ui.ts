import { create } from "zustand";
import { persist } from "zustand/middleware";

export type Inspector =
  | { kind: "asset"; id: string }
  | { kind: "incident"; id: string }
  | { kind: "component"; id: string; assetId: string }
  | { kind: "document"; id: string; chunkId?: string }
  | { kind: "graph-node"; id: string; data: Record<string, unknown> }
  | null;

export interface SessionUser {
  user_id: string;
  email: string;
  name: string;
  role: string;
  clearance: string[];
  permissions: string[];
}

interface UiState {
  theme: "dark" | "light";
  perfMode: boolean;
  railOpen: boolean;
  inspector: Inspector;
  paletteOpen: boolean;
  helpOpen: boolean;
  token: string | null;
  user: SessionUser | null;
  focusAsset: string | null;
  setTheme: (t: "dark" | "light") => void;
  setPerfMode: (v: boolean) => void;
  toggleRail: () => void;
  inspect: (i: Inspector) => void;
  setPalette: (v: boolean) => void;
  setHelp: (v: boolean) => void;
  setSession: (token: string | null, user: SessionUser | null) => void;
  setFocusAsset: (id: string | null) => void;
}

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      theme: "dark",
      perfMode: false,
      railOpen: true,
      inspector: null,
      paletteOpen: false,
      helpOpen: false,
      token: null,
      user: null,
      focusAsset: null,
      setTheme: (theme) => set({ theme }),
      setPerfMode: (perfMode) => set({ perfMode }),
      toggleRail: () => set((s) => ({ railOpen: !s.railOpen })),
      inspect: (inspector) => set({ inspector }),
      setPalette: (paletteOpen) => set({ paletteOpen }),
      setHelp: (helpOpen) => set({ helpOpen }),
      setSession: (token, user) => set({ token, user, inspector: null }),
      setFocusAsset: (focusAsset) => set({ focusAsset }),
    }),
    {
      name: "failureintel-ui",
      partialize: (s) => ({
        theme: s.theme,
        perfMode: s.perfMode,
        railOpen: s.railOpen,
        token: s.token,
        user: s.user,
        focusAsset: s.focusAsset,
      }),
    },
  ),
);

export const can = (user: SessionUser | null, permission: string) => !!user?.permissions.includes(permission);

/** prefers-reduced-motion, live */
export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
