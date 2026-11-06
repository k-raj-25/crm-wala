"use client";
import { Suspense } from "react";
import { InventoryList } from "@/components/inventory/inventory-list";

export default function Page() { return <Suspense><InventoryList /></Suspense>; }
