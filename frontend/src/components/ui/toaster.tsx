"use client";

import { Button, Callout, Icon, Intent } from "@blueprintjs/core";
import { useToastStore } from "@/store/toast-store";
import type { ToastTone } from "@/store/toast-store";

const TONE_META: Record<ToastTone, { intent: Intent; icon: string }> = {
  success: { intent: Intent.SUCCESS, icon: "tick" },
  error: { intent: Intent.DANGER, icon: "error" },
  warn: { intent: Intent.WARNING, icon: "warning-sign" },
  info: { intent: Intent.PRIMARY, icon: "info-sign" },
};

export function Toaster() {
  const { toasts, dismiss } = useToastStore();

  if (!toasts.length) return null;

  return (
    <div
      className="fixed bottom-6 right-6 z-50 flex w-full max-w-sm flex-col gap-2"
      role="log"
      aria-live="polite"
      aria-label="Notifications"
    >
      {toasts.map((toast) => {
        const meta = TONE_META[toast.tone];
        return (
          <Callout
            key={toast.id}
            intent={meta.intent}
            icon={<Icon icon={meta.icon as never} />}
            title={toast.tone.toUpperCase()}
            className="bp6-callout border border-shell-border/60 bg-shell-panel/90 shadow-lg backdrop-blur"
          >
            <div className="flex items-start gap-3">
              <span className="flex-1 text-sm leading-snug text-shell-ink">{toast.message}</span>
              <Button minimal icon="cross" onClick={() => dismiss(toast.id)} aria-label="Dismiss" />
            </div>
          </Callout>
        );
      })}
    </div>
  );
}
