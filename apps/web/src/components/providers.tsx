"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CalmBackground, LiquidGlass, ThemeProvider, ToastProvider, TooltipProvider } from "@crm/ui";
import { useState } from "react";
import { ApiError } from "@crm/ui";
import { LanguageProvider } from "@/lib/i18n";
import { PwaRoot } from "@/components/pwa/pwa";
import { SleepWatcher } from "@/lib/sleep-mode";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000, refetchOnWindowFocus: false,
        retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500 && err.status !== 0) && count < 2,
      },
    },
  }));
  return (
    <QueryClientProvider client={client}>
      <LanguageProvider><ThemeProvider><TooltipProvider><ToastProvider>{children}<PwaRoot /><SleepWatcher /></ToastProvider></TooltipProvider></ThemeProvider></LanguageProvider>
      <LiquidGlass />
      <CalmBackground />
    </QueryClientProvider>
  );
}
