import { QueryClient } from "@tanstack/react-query";

export function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        staleTime: 60_000,        // 1 min — most reads are stable
        gcTime: 5 * 60_000,       // 5 min garbage collection
        retry: 1,
        refetchOnReconnect: true,
      },
    },
  });
}

// Shared staleTime presets for useClientQuery.
export const STALE = {
  realtime: 0,            // audit log, live alerts
  fast: 15_000,           // fleet telemetry, worker state
  normal: 60_000,         // command, narratives (default)
  slow: 5 * 60_000,       // NTI scores, campaigns, briefs
  static: 30 * 60_000,    // weights, policy versions, role lists
} as const;
