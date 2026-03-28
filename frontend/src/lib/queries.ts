"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useToastStore } from "@/store/toast-store";

export function useClientQuery<T>(
  queryKey: unknown[],
  queryFn: () => Promise<T>,
  options?: { staleTime?: number; enabled?: boolean }
) {
  return useQuery({
    queryKey,
    queryFn,
    staleTime: options?.staleTime,
    enabled: options?.enabled,
  });
}

type ActionOptions = {
  invalidateKeys?: unknown[][];
  successMessage?: string;
  errorMessage?: string;
};

export function useApiActionFn<TResult = unknown, TBody = unknown>(
  mutationFn: (body: TBody) => Promise<TResult>,
  invalidateKeysOrOptions?: unknown[][] | ActionOptions,
  toastMessages?: { success?: string; error?: string }
) {
  const queryClient = useQueryClient();
  const push = useToastStore((s) => s.push);

  const isOptionsObj =
    invalidateKeysOrOptions != null &&
    !Array.isArray(invalidateKeysOrOptions);

  const invalidateKeys = isOptionsObj
    ? (invalidateKeysOrOptions as ActionOptions).invalidateKeys
    : (invalidateKeysOrOptions as unknown[][] | undefined);

  const successMsg = isOptionsObj
    ? (invalidateKeysOrOptions as ActionOptions).successMessage
    : toastMessages?.success;

  const errorMsg = isOptionsObj
    ? (invalidateKeysOrOptions as ActionOptions).errorMessage
    : toastMessages?.error;

  return useMutation<TResult, Error, TBody>({
    mutationFn,
    onSuccess: () => {
      if (invalidateKeys) {
        for (const key of invalidateKeys) {
          queryClient.invalidateQueries({ queryKey: key });
        }
      }
      if (successMsg) push(successMsg, "success");
    },
    onError: (err) => {
      push(errorMsg || err.message || "Action failed.", "error");
    },
  });
}
