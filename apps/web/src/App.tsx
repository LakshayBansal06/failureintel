import * as RTooltip from "@radix-ui/react-tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Component, Suspense, lazy, useEffect, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ApiError } from "./api/client";
import { AppShell } from "./components/shell/AppShell";
import { Toaster } from "./components/ui/overlays";
import { Button, Scanline, Skeleton } from "./components/ui/primitives";
import { LoginPage } from "./pages/Login";
import { useUi } from "./store/ui";

const Overview = lazy(() => import("./pages/Overview"));
const Assets = lazy(() => import("./pages/Assets"));
const Graph = lazy(() => import("./pages/Graph"));
const Sensors = lazy(() => import("./pages/Sensors"));
const Investigations = lazy(() => import("./pages/Investigations"));
const Memory = lazy(() => import("./pages/Memory"));
const Evidence = lazy(() => import("./pages/Evidence"));
const Benchmark = lazy(() => import("./pages/Benchmark"));
const Ingestion = lazy(() => import("./pages/Ingestion"));
const Settings = lazy(() => import("./pages/Settings"));
const Design = lazy(() => import("./pages/Design"));

const qc = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (n, err) => !(err instanceof ApiError && [401, 403, 404, 422].includes(err.status)) && n < 2,
    },
  },
});

class RouteBoundary extends Component<{ children: ReactNode; resetKey: string }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidUpdate(prev: { resetKey: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }
  render() {
    if (this.state.error)
      return (
        <div role="alert" className="flex h-full flex-col items-center justify-center gap-3 p-10 text-center">
          <span className="micro text-vermilion">view fault</span>
          <p className="max-w-lg text-steel">{this.state.error.message}</p>
          <Button onClick={() => this.setState({ error: null })}>Reload view</Button>
        </div>
      );
    return this.props.children;
  }
}

function PageFallback() {
  return (
    <div className="flex h-full flex-col gap-3 p-4" aria-busy="true" aria-label="Loading view">
      <Scanline />
      <div className="grid grid-cols-4 gap-3">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-20" />
        ))}
      </div>
      <Skeleton className="h-[52vh]" />
    </div>
  );
}

function Routed() {
  const loc = useLocation();
  const token = useUi((s) => s.token);
  if (!token) return <LoginPage />;
  return (
    <AppShell>
      <RouteBoundary resetKey={loc.pathname}>
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/assets" element={<Assets />} />
            <Route path="/graph" element={<Graph />} />
            <Route path="/sensors" element={<Sensors />} />
            <Route path="/investigations" element={<Investigations />} />
            <Route path="/memory" element={<Memory />} />
            <Route path="/evidence" element={<Evidence />} />
            <Route path="/benchmark" element={<Benchmark />} />
            <Route path="/ingestion" element={<Ingestion />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="/design" element={<Design />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </RouteBoundary>
    </AppShell>
  );
}

function ThemeSync() {
  const theme = useUi((s) => s.theme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  return null;
}

export function App() {
  return (
    <QueryClientProvider client={qc}>
      <RTooltip.Provider delayDuration={250}>
        <ThemeSync />
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <Routed />
        </BrowserRouter>
        <Toaster />
      </RTooltip.Provider>
    </QueryClientProvider>
  );
}
