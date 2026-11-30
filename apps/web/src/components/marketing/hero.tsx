"use client";
import { motion } from "framer-motion";
import { Play } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@crm/ui";
import { BuildingHero } from "./building-preview";
import { DemoDialog } from "./demo-dialog";
import { Container } from "./primitives";

const EASE = [0.22, 1, 0.36, 1] as const;

export function Hero() {
  const [demo, setDemo] = useState(false);
  return (
    <section className="relative overflow-hidden pb-20 pt-28 sm:pb-28 sm:pt-36">
      <Container>
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease: EASE }}
          className="grid gap-8 lg:grid-cols-[1.25fr_1fr] lg:items-end lg:gap-16">
          <h1 className="text-balance text-[40px] font-medium leading-[1.04] tracking-[-0.02em] sm:text-[64px] sm:tracking-[-0.03em]">
            See every flat you sell in one glance
          </h1>
          <div>
            <p className="max-w-md text-pretty text-lg leading-[1.6] text-fg-muted">
              A CRM made for property brokers. Open a tower, see which flats are vacant, held, sold or rented, and get on with the call.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
              <Button asChild size="lg" className="h-12 rounded-[10px] px-5"><Link href="/signup">Start free trial</Link></Button>
              <Button variant="secondary" size="lg" className="h-12 rounded-[10px] px-5" onClick={() => setDemo(true)}><Play className="fill-current" /> Watch demo</Button>
            </div>
            <p className="mt-4 text-[13px] text-fg-subtle">3 days free, no credit card</p>
          </div>
        </motion.div>
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.08, duration: 0.5, ease: EASE }} className="mt-14 sm:mt-20">
          <BuildingHero />
        </motion.div>
      </Container>
      <DemoDialog open={demo} onOpenChange={setDemo} />
    </section>
  );
}
