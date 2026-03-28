"use client";

import { create } from "zustand";
import type { RoleMode } from "@/lib/types";

type WorkspaceState = {
  activeTenant: string;
  activeRoleMode: RoleMode;
  selectedNarrativeId: number | null;
  activeWorkspace: string;
  presentationMode: boolean;
  filters: Record<string, string>;
  timeWindow: string;
  setActiveTenant: (tenant: string) => void;
  setActiveRoleMode: (mode: RoleMode) => void;
  setSelectedNarrativeId: (id: number | null) => void;
  setActiveWorkspace: (workspace: string) => void;
  togglePresentationMode: () => void;
  setFilter: (key: string, value: string) => void;
  setTimeWindow: (window: string) => void;
};

export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  activeTenant: "default",
  activeRoleMode: "analyst",
  selectedNarrativeId: null,
  activeWorkspace: "command",
  presentationMode: false,
  filters: {},
  timeWindow: "24h",
  setActiveTenant: (activeTenant) => set({ activeTenant }),
  setActiveRoleMode: (activeRoleMode) => set({ activeRoleMode }),
  setSelectedNarrativeId: (selectedNarrativeId) => set({ selectedNarrativeId }),
  setActiveWorkspace: (activeWorkspace) => set({ activeWorkspace }),
  togglePresentationMode: () => set((state) => ({ presentationMode: !state.presentationMode })),
  setFilter: (key, value) =>
    set((state) => ({
      filters: {
        ...state.filters,
        [key]: value
      }
    })),
  setTimeWindow: (timeWindow) => set({ timeWindow })
}));
