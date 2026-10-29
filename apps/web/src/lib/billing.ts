"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export type AuthConfig = { google_enabled: boolean; require_email_verification: boolean; trial_days: number; signups_enabled: boolean; dev_mode: boolean; billing_enabled: boolean };

export function useAuthConfig() {
  return useQuery({ queryKey: ["auth-config"], queryFn: () => api.get<AuthConfig>("/api/v1/auth/config"), staleTime: Infinity });
}

/** False when the server runs with BILLING_PROVIDER=off: no plans, prices, trial or payment wording anywhere. Treated as on until the answer arrives. */
export function useBillingOn() {
  return useAuthConfig().data?.billing_enabled !== false;
}

/** The sign-up button label on public pages. */
export function useSignupLabel(caps = false) {
  return useBillingOn() ? (caps ? "Start Free Trial" : "Start free trial") : (caps ? "Get Started" : "Get started");
}
