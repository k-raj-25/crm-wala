"use client";
import { Suspense } from "react";
import { ClientMode } from "@/components/map/client-mode";

/** Client mode lives outside /app so no CRM menu, chat window or alert pop-up shows while the client holds the phone. */
export default function Page() {
  return <Suspense><ClientMode /></Suspense>;
}
