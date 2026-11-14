import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, Mail, ShieldCheck } from "lucide-react";
import { Nav } from "@/components/marketing/nav";
import { Container } from "@/components/marketing/primitives";
import { Footer } from "@/components/marketing/sections-c";

/* ---------------------------------------------------------------------------------------------------------------------------
   FILL THESE IN BEFORE GOING LIVE, then have a lawyer review the whole policy.
   Anything still in [square brackets] is drawn as a dashed yellow box on the page so it can't be missed.
   --------------------------------------------------------------------------------------------------------------------------- */
const COMPANY = "CRM Wala";
const BRAND = "CRM Wala";
const ADDRESS = "Spaze iTech Park, Sector 49, Gurugram, Haryana, India";
const EMAIL = "[rajput.kamal97@gmail.com.com]";
const GRIEVANCE = "[Grievance Officer name]";
const UPDATED = "14 November 2026";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description: "How CRM Wala collects, uses, shares and protects information, for the realtors who use it and the clients they work with.",
};

function Fill({ children }: { children: string }) {
  if (!children.startsWith("[")) return <>{children}</>;
  return <mark className="rounded-md border border-dashed border-warning bg-warning-soft px-1.5 py-0.5 font-medium text-warning">{children}</mark>;
}

const SECTIONS: [string, string][] = [
  ["who", "Who we are"], ["two-kinds", "Two kinds of information"], ["collect", "What we collect"], ["use", "How we use it"],
  ["share", "Who we share it with"], ["ai", "AI features"], ["cookies", "Cookies and storage"], ["retention", "How long we keep it"],
  ["security", "How we protect it"], ["rights", "Your rights"], ["clients", "If you are a client of a realtor"], ["children", "Children"],
  ["transfers", "Where data is stored"], ["changes", "Changes to this policy"], ["contact", "Contact us"],
];

function H({ id, n, children }: { id: string; n: number; children: React.ReactNode }) {
  return (
    <h2 id={id} className="scroll-mt-28 flex items-baseline gap-3 pt-10 text-xl font-semibold tracking-[-0.01em] first:pt-0 sm:text-2xl">
      <span className="tabular text-sm font-semibold text-fg-subtle">{String(n).padStart(2, "0")}</span>{children}
    </h2>
  );
}
const P = ({ children }: { children: React.ReactNode }) => <p className="mt-3 text-[0.9375rem] leading-relaxed text-fg-muted">{children}</p>;
const UL = ({ items }: { items: React.ReactNode[] }) => (
  <ul className="mt-3 space-y-2 text-[0.9375rem] leading-relaxed text-fg-muted">
    {items.map((t, i) => <li key={i} className="flex gap-2.5"><span aria-hidden className="mt-[0.6em] size-1.5 shrink-0 rounded-full bg-border-strong" /><span className="min-w-0">{t}</span></li>)}
  </ul>
);
const B = ({ children }: { children: React.ReactNode }) => <strong className="font-semibold text-fg">{children}</strong>;

const PROVIDERS: [string, string, string][] = [
  ["WhatsApp Business (Meta)", "Sending and receiving WhatsApp messages and templates", "Only if your company connects WhatsApp"],
  ["Exotel or Twilio", "Placing calls from the company number, call details and any recordings", "Only if your company turns on calling"],
  ["Your company email provider", "Sending emails from your own company address, and reading portal enquiry emails you allow", "Only if your company connects email"],
  ["AI providers (such as OpenAI, Anthropic or Google)", "Answering AI assistant requests with your company's own key", "Only if your company adds an AI key"],
  ["Property portals (such as 99acres, NoBroker)", "Bringing in enquiries from your own portal accounts", "Only if your company connects them"],
  ["Google sign-in", "Letting you sign in with your Google account", "Only if you choose Sign in with Google"],
  ["Payment processors (such as Razorpay or Stripe)", "Taking subscription payments. Card details go to them, never to us", "When you pay for a plan"],
  ["Hosting, storage and error monitoring", "Running the service, storing files and photos, and spotting crashes", "Always"],
];

export default function PrivacyPolicy() {
  return (
    <div className="noir min-h-dvh">
      <Nav />
      <main className="pb-10 pt-32 sm:pt-40">
        <Container>
          <div className="mx-auto max-w-3xl text-center">
            <p className="mb-4 inline-flex items-center gap-2.5 text-[0.75rem] font-medium text-fg-muted"><ShieldCheck className="size-3.5" />Legal</p>
            <h1 className="text-balance text-4xl font-semibold tracking-[-0.02em] sm:text-[52px] sm:leading-[1.08]">Privacy Policy</h1>
            <p className="mx-auto mt-4 max-w-xl text-pretty text-[0.9375rem] leading-relaxed text-fg-muted sm:text-base">
              What we collect, why, who we share it with and the choices you have. Written in plain English.
            </p>
            <p className="mt-3 text-sm text-fg-subtle">Last updated <span translate="no">{UPDATED}</span></p>
          </div>

          <div className="mt-14 grid gap-8 lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-10">
            <nav aria-label="On this page" className="hidden lg:block">
              <div className="glass sticky top-28 rounded-2xl border border-border bg-surface p-4">
                <p className="mb-2 px-2 text-xs font-semibold text-fg-subtle">On this page</p>
                <ol className="space-y-0.5" translate="no">
                  {SECTIONS.map(([id, t]) => <li key={id}><a href={`#${id}`} className="block rounded-lg px-2 py-1.5 text-[0.8125rem] text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg">{t}</a></li>)}
                </ol>
              </div>
            </nav>

            <article translate="no" lang="en" className="glass min-w-0 rounded-[1.25rem] border border-border bg-surface px-5 py-8 sm:px-10 sm:py-12">
              <H id="who" n={1}>Who we are</H>
              <P>{BRAND} is a CRM for real estate businesses, run by <Fill>{COMPANY}</Fill>, <Fill>{ADDRESS}</Fill> (&ldquo;we&rdquo;, &ldquo;us&rdquo;). This policy covers our website, the {BRAND} web app and the installable phone app, and the pages we host for your clients, such as shared society pages and comparison PDFs.</P>

              <H id="two-kinds" n={2}>Two kinds of information</H>
              <P>A CRM holds two quite different kinds of information, and we treat them differently.</P>
              <UL items={[
                <><B>Account information</B> is about the people who use {BRAND}: owners, managers and sales reps. We decide how it is used, as described here.</>,
                <><B>Customer data</B> is everything a company puts into its workspace: leads, clients, their family members, phone numbers, budgets, notes, visits, deals and documents. The real estate company that owns the workspace decides what goes in and how it is used. We process it on their behalf and only to provide the service to them.</>,
              ]} />

              <H id="collect" n={3}>What we collect</H>
              <UL items={[
                <><B>Account details:</B> name, work email, phone number, company name, team size, role, password (stored only as a secure hash) and two-step verification settings.</>,
                <><B>Customer data your team adds:</B> names, phone numbers, email addresses, preferred areas and budgets, notes, tags, site visits, promises, bookings, rentals, uploaded documents, brochures and photos.</>,
                <><B>Messages and calls:</B> WhatsApp messages sent and received through your company&apos;s connected number, emails sent from your company email, call times, durations and outcomes, and recordings where your calling provider makes them.</>,
                <><B>Attendance location:</B> when a team member checks in or out, the location at that moment, if the company uses attendance. It is not tracked in between.</>,
                <><B>Connection settings:</B> the keys and passwords your company enters to connect WhatsApp, calling, email, portals or AI. These are stored encrypted.</>,
                <><B>Usage and device information:</B> IP address, browser and device type, pages used, errors, and an audit log of sensitive actions such as revealing a hidden phone number or signing in.</>,
                <><B>Shared pages:</B> when a client opens a society page or link your team sent, we record that it was opened and when, so your team knows the client is looking.</>,
                <><B>Billing:</B> plan, invoices and payment status. Card and bank details are handled by the payment processor and never reach our servers.</>,
              ]} />

              <H id="use" n={4}>How we use it</H>
              <UL items={[
                "To run the CRM: show your projects, towers and flats, route leads, send the messages and make the calls your team asks for, and remind people what to do next.",
                "To keep accounts secure: sign-in, two-step verification, spotting misuse and keeping audit logs.",
                "To support you when you ask, including viewing a workspace with a time-limited permission that is logged.",
                "To bill for plans and send service emails such as password resets, invites and important changes.",
                "To improve the product using usage patterns and error reports. We do not use your customer data to train AI models.",
                "To meet legal obligations, such as tax records or a valid request from authorities.",
              ]} />
              <P>We do not sell personal information, and we do not use your clients&apos; details to market anything to them ourselves.</P>

              <H id="share" n={5}>Who we share it with</H>
              <P>We share information only with the providers needed to do what your company asked, and only the part they need. Most of them are switched on by the company owner; nothing is sent to a provider your company hasn&apos;t connected.</P>
              <div className="mt-5 overflow-hidden rounded-xl border border-border">
                <table className="w-full text-left text-sm">
                  <thead className="bg-surface-hover text-fg"><tr><th className="px-4 py-2.5 font-semibold">Provider</th><th className="hidden px-4 py-2.5 font-semibold sm:table-cell">What for</th><th className="px-4 py-2.5 font-semibold">When</th></tr></thead>
                  <tbody className="divide-y divide-border text-fg-muted">
                    {PROVIDERS.map(([p, w, when]) => (
                      <tr key={p}><td className="px-4 py-3 align-top"><span className="font-medium text-fg">{p}</span><span className="mt-1 block sm:hidden">{w}</span></td><td className="hidden px-4 py-3 align-top sm:table-cell">{w}</td><td className="px-4 py-3 align-top">{when}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <P>Each provider handles data under its own terms and privacy policy. We may also share information if the law requires it, to protect people from harm, or as part of a merger or sale of the business, in which case this policy continues to apply.</P>

              <H id="ai" n={6}>AI features</H>
              <P>The AI assistant uses the AI key your company adds. When someone asks it something, the question and the CRM details it needs are sent to that AI provider under your company&apos;s own account with them. Every change the assistant suggests waits for a person to confirm it. Without a key, the assistant runs in a basic mode that does not send anything to an AI provider.</P>

              <H id="cookies" n={7}>Cookies and storage</H>
              <P>We use a sign-in cookie to keep you signed in, and your browser stores small preferences such as theme, language and text size. The installable app keeps a copy of the app&apos;s code so it opens fast, never your leads or client numbers, and signing out clears what the phone was holding. We do not use advertising cookies.</P>

              <H id="retention" n={8}>How long we keep it</H>
              <UL items={[
                "Customer data stays for as long as the company's workspace exists. A trial ending does not delete it.",
                <>When a company asks us to close its workspace, we delete its customer data within <Fill>[90]</Fill> days, except backups, which roll off within a further <Fill>[30]</Fill> days.</>,
                "Account information is kept while the account is active and for a reasonable time after, to handle questions, billing and disputes.",
                "Invoices and records we must keep by law are kept for as long as the law requires.",
                <>Security and audit logs are kept for <Fill>[12]</Fill> months.</>,
              ]} />

              <H id="security" n={9}>How we protect it</H>
              <UL items={[
                "Every connection is encrypted (HTTPS), and connection keys and passwords are encrypted when stored.",
                "Each company's data is kept separate from every other company's.",
                "Roles control who sees what. Client phone numbers can be hidden from employees, and every reveal is logged.",
                "Two-step verification is available for every account.",
                "Access by our staff is limited, time-bound and logged.",
              ]} />
              <P>No system is perfectly secure. If a breach affects your information, we will tell you and the authorities as the law requires.</P>

              <H id="rights" n={10}>Your rights</H>
              <P>Depending on where you live, including under India&apos;s Digital Personal Data Protection Act, 2023, you can ask to see the personal information we hold about you, correct it, delete it, or withdraw consent you have given. You can also name someone to act for you, and complain to us or to the data protection authority. Write to <Fill>{EMAIL}</Fill> and we will reply within <Fill>[30]</Fill> days.</P>

              <H id="clients" n={11}>If you are a client of a realtor</H>
              <P>If a real estate company using {BRAND} has your details, that company decides how they are used. Please contact them first to see, correct or delete your information, or to stop WhatsApp or email messages. If you can&apos;t reach them, write to us and we will help pass your request on.</P>

              <H id="children" n={12}>Children</H>
              <P>{BRAND} is a business tool for adults. We do not knowingly collect information from anyone under 18.</P>

              <H id="transfers" n={13}>Where data is stored</H>
              <P>Data is stored with our hosting provider in <Fill>[country or region]</Fill>. Some providers listed above may handle data in other countries; when they do, we rely on their safeguards and the protections the law requires.</P>

              <H id="changes" n={14}>Changes to this policy</H>
              <P>When we change this policy we update the date at the top. For important changes we also tell workspace owners by email or in the app before they take effect.</P>

              <H id="contact" n={15}>Contact us</H>
              <P>Questions, requests or complaints about privacy:</P>
              <div className="mt-4 grid gap-3 rounded-xl border border-border bg-surface-hover/50 p-4 text-[0.9375rem] text-fg-muted sm:grid-cols-2">
                <div><p className="text-xs font-semibold text-fg-subtle">Email</p><p className="mt-1 flex items-center gap-2"><Mail className="size-4 shrink-0" /><Fill>{EMAIL}</Fill></p></div>
                <div><p className="text-xs font-semibold text-fg-subtle">Grievance Officer</p><p className="mt-1"><Fill>{GRIEVANCE}</Fill></p></div>
                <div className="sm:col-span-2"><p className="text-xs font-semibold text-fg-subtle">Post</p><p className="mt-1"><Fill>{COMPANY}</Fill>, <Fill>{ADDRESS}</Fill></p></div>
              </div>
            </article>
          </div>

          <div className="mt-10 text-center">
            <Link href="/" className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"><ArrowLeft className="size-3.5" />Back to home</Link>
          </div>
        </Container>
      </main>
      <Footer />
    </div>
  );
}
