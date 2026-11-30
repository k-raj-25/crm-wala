"use client";
import { Menu, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, Logo, ThemeToggle, cn } from "@crm/ui";
import { Container } from "./primitives";
import { LanguageMenu } from "../i18n/language-picker";

// "/#..." so the menu also works from other public pages such as /privacy
const LINKS = [["Building view", "/#product"], ["Features", "/#features"], ["AI", "/#ai"], ["Automation", "/#automation"], ["Pricing", "/#pricing"], ["FAQ", "/#faq"]];

export function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8);
    on(); window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  return (
    <header className={cn("fixed inset-x-0 top-0 z-40 border-b bg-bg transition-[border-color] duration-150", scrolled || open ? "border-border" : "border-transparent")}>
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-8">
        <Link href="/" aria-label="CRM Wala home"><Logo /></Link>
        <nav className="mr-auto ml-8 hidden items-center gap-1 md:flex" aria-label="Primary">
          {LINKS.map(([l, h]) => <a key={h} href={h} className="rounded-[8px] px-3 py-2 text-sm text-fg-muted transition-colors hover:text-fg">{l}</a>)}
        </nav>
        <div className="flex items-center gap-1">
          <LanguageMenu compact />
          <ThemeToggle />
          <Link href="/login" className="hidden rounded-[8px] px-3 py-2 text-sm text-fg-muted transition-colors hover:text-fg sm:inline-flex">Sign in</Link>
          <Button asChild className="ml-1 hidden rounded-[8px] sm:inline-flex"><Link href="/signup">Start free trial</Link></Button>
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? <X /> : <Menu />}</Button>
        </div>
      </div>
      {open && (
        <div className="animate-fade-in border-t border-border bg-bg md:hidden">
          <Container className="flex flex-col gap-1 py-4">
            {LINKS.map(([l, h]) => <a key={h} href={h} onClick={() => setOpen(false)} className="rounded-[8px] px-3 py-2.5 text-[15px] text-fg-muted hover:bg-surface-hover hover:text-fg">{l}</a>)}
            <div className="mt-2 grid grid-cols-2 gap-2"><Button asChild variant="secondary" className="rounded-[8px]"><Link href="/login">Sign in</Link></Button><Button asChild className="rounded-[8px]"><Link href="/signup">Start free trial</Link></Button></div>
          </Container>
        </div>
      )}
    </header>
  );
}
