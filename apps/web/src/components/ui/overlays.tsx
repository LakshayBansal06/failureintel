import * as RDialog from "@radix-ui/react-dialog";
import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { create } from "zustand";
import { cx } from "@/lib/format";
import { IconButton } from "./primitives";

/* ------------------------------------------------------------------ Dialog */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  width = 560,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  width?: number;
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-[70] bg-obsidian/70 backdrop-blur-[2px]" />
        <RDialog.Content
          className="ticks surface fixed left-1/2 top-[12vh] z-[71] max-h-[78vh] -translate-x-1/2 overflow-auto bg-panel shadow-raised"
          style={{ width: `min(${width}px, 94vw)` }}
        >
          <header className="flex h-10 items-center border-b border-hairline px-4">
            <RDialog.Title className="font-display text-lg font-semibold uppercase tracking-wide">
              {title}
            </RDialog.Title>
            <RDialog.Close asChild>
              <IconButton label="Close dialog" className="ml-auto">
                <X />
              </IconButton>
            </RDialog.Close>
          </header>
          {description ? (
            <RDialog.Description className="px-4 pt-3 text-sm text-steel">{description}</RDialog.Description>
          ) : (
            <RDialog.Description className="sr-only">{title}</RDialog.Description>
          )}
          <div className="p-4">{children}</div>
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

/* ------------------------------------------------------------------ Toasts */
interface Toast {
  id: number;
  tone: "ok" | "error" | "info";
  title: string;
  body?: string;
}
const useToasts = create<{ items: Toast[]; push: (t: Omit<Toast, "id">) => void; drop: (id: number) => void }>(
  (set) => ({
    items: [],
    push: (t) => set((s) => ({ items: [...s.items.slice(-3), { ...t, id: Date.now() + Math.random() }] })),
    drop: (id) => set((s) => ({ items: s.items.filter((x) => x.id !== id) })),
  }),
);
export const toast = {
  ok: (title: string, body?: string) => useToasts.getState().push({ tone: "ok", title, body }),
  error: (title: string, body?: string) => useToasts.getState().push({ tone: "error", title, body }),
  info: (title: string, body?: string) => useToasts.getState().push({ tone: "info", title, body }),
};

function ToastItem({ t }: { t: Toast }) {
  const drop = useToasts((s) => s.drop);
  useEffect(() => {
    const h = setTimeout(() => drop(t.id), t.tone === "error" ? 7000 : 4200);
    return () => clearTimeout(h);
  }, [t, drop]);
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: 24 }}
      transition={{ duration: 0.18, ease: [0.22, 0.61, 0.36, 1] }}
      role={t.tone === "error" ? "alert" : "status"}
      className={cx(
        "surface pointer-events-auto flex w-80 items-start gap-2 border-l-2 bg-raised p-3 shadow-raised",
        t.tone === "ok" ? "border-l-moss" : t.tone === "error" ? "border-l-vermilion" : "border-l-cyan",
      )}
    >
      <div className="min-w-0 flex-1">
        <p className="text-base font-medium text-bone">{t.title}</p>
        {t.body && <p className="mt-0.5 text-sm text-steel">{t.body}</p>}
      </div>
      <IconButton label="Dismiss notification" onClick={() => drop(t.id)}>
        <X />
      </IconButton>
    </motion.div>
  );
}

export function Toaster() {
  const items = useToasts((s) => s.items);
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[100] flex flex-col gap-2" aria-live="polite">
      <AnimatePresence initial={false}>
        {items.map((t) => (
          <ToastItem key={t.id} t={t} />
        ))}
      </AnimatePresence>
    </div>
  );
}
