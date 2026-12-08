import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { motion, useReducedMotion } from "framer-motion";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api, unwrap } from "@/api/client";
import { Button, FieldLabel, Ruler } from "@/components/ui/primitives";
import { cx } from "@/lib/format";
import { useUi } from "@/store/ui";

const schema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(1, "Password is required"),
});
type Form = z.infer<typeof schema>;

const ROLE_NOTE: Record<string, string> = {
  engineer: "Investigate incidents, upload documents, review findings. Internal records only.",
  reliability: "Adds restricted records, entity review, benchmark runs and model training.",
  manager: "Read access including restricted records, metrics and audit log.",
  admin: "All access levels including confidential documents.",
};

export function LoginPage() {
  const setSession = useUi((s) => s.setSession);
  const reduce = useReducedMotion();
  const [err, setErr] = useState<string | null>(null);
  const demo = useQuery({ queryKey: ["demo-users"], queryFn: () => unwrap(api.GET("/api/v1/auth/demo-users")) });
  const { register, handleSubmit, setValue, watch, formState } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: { email: "", password: "" },
  });
  const email = watch("email");
  const onSubmit = async (f: Form) => {
    setErr(null);
    try {
      const res = await unwrap(api.POST("/api/v1/auth/login", { body: f }));
      setSession(res.access_token, res.user as never);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Sign-in failed");
    }
  };
  return (
    <main className="grid-bg flex min-h-full items-center justify-center p-6">
      <motion.div
        initial={reduce ? false : { opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.25, ease: [0.22, 0.61, 0.36, 1] }}
        className="grid w-[min(920px,96vw)] grid-cols-1 gap-0 md:grid-cols-[1.1fr_minmax(0,1fr)]"
      >
        <section className="ticks surface flex flex-col justify-between gap-8 border-r-0 bg-graphite p-8">
          <div>
            <div className="flex items-center gap-3">
              <img src="/mark.svg" alt="" className="h-8 w-8" />
              <span className="font-display text-3xl font-semibold tracking-[0.08em]">FAILUREINTEL</span>
            </div>
            <p className="micro mt-2">temporal · evidence-grounded · failure intelligence</p>
          </div>
          <div>
            <p className="font-display text-4xl font-semibold uppercase leading-[0.95] tracking-wide text-bone">
              Remember failures.
              <br />
              <span className="text-steel">Understand causes.</span>
              <br />
              <span className="text-amber">Prevent recurrence.</span>
            </p>
            <p className="mt-4 max-w-sm text-sm text-steel">
              Decision support for rotating machinery and bearings. Hypotheses are ranked from traceable evidence and
              always require qualified human review.
            </p>
          </div>
          <div>
            <Ruler ticks={36} />
            <p className="mt-2 font-mono text-2xs text-dim">
              All data in this deployment is synthetic and labelled as such.
            </p>
          </div>
        </section>
        <section className="surface bg-panel p-8">
          <h1 className="font-display text-2xl font-semibold uppercase tracking-wide">Sign in</h1>
          <p className="mb-5 text-sm text-steel">Use a seeded role account. Access filters follow the role.</p>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            <div>
              <FieldLabel htmlFor="email">Email</FieldLabel>
              <input
                id="email"
                type="email"
                autoComplete="username"
                className="field"
                {...register("email")}
                aria-invalid={!!formState.errors.email}
              />
              {formState.errors.email && (
                <p className="mt-1 text-xs text-vermilion">{formState.errors.email.message}</p>
              )}
            </div>
            <div>
              <FieldLabel htmlFor="password" hint="seeded demo password: failureintel-demo">
                Password
              </FieldLabel>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                className="field"
                {...register("password")}
                aria-invalid={!!formState.errors.password}
              />
              {formState.errors.password && (
                <p className="mt-1 text-xs text-vermilion">{formState.errors.password.message}</p>
              )}
            </div>
            {err && (
              <p role="alert" className="text-sm text-vermilion">
                {err}
              </p>
            )}
            <Button type="submit" variant="primary" className="w-full" loading={formState.isSubmitting}>
              Sign in
            </Button>
          </form>
          {demo.data && demo.data.length > 0 && (
            <div className="mt-6">
              <p className="micro mb-2">demo roles</p>
              <div className="grid grid-cols-2 gap-1.5" role="list">
                {demo.data.map((u) => (
                  <button
                    key={u.email}
                    role="listitem"
                    type="button"
                    onClick={() => setValue("email", u.email, { shouldValidate: true })}
                    className={cx(
                      "rounded-xs border px-2.5 py-2 text-left transition-colors",
                      email === u.email ? "border-amber/70 bg-amber/[0.06]" : "border-hairline hover:border-slate",
                    )}
                  >
                    <span className="font-mono text-2xs uppercase tracking-label text-amber">{u.role}</span>
                    <span className="block text-sm text-bone">{u.name}</span>
                    <span className="block text-2xs leading-4 text-dim">{ROLE_NOTE[u.role]}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>
      </motion.div>
    </main>
  );
}
