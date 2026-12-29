/** The guided tour and the "try it" walkthroughs. Each step points at an element marked `data-tour="…"` on the real screens.
 *
 * - A plain step shows a Next button; the highlighted thing can't be clicked, so a tour never changes anything.
 * - A `click` step waits for the person to press the highlighted thing themselves, and moves on when they do.
 * - A `practice` step lets them fill a real form; pressing its save button is caught, nothing is sent and the walkthrough ends.
 * - An `optional` step is skipped quietly when its thing isn't on screen (no leads yet, a phone layout, a switched-off feature).
 * Tutorials name a walkthrough by key (backend/app/services/training.py, `walkthrough`). */

export type Step = {
  /** a data-tour value, or several separated by commas (the first one visible on screen wins); none = a card in the middle */
  target?: string;
  title: string;
  body: string;
  click?: boolean;
  practice?: boolean;
  optional?: boolean;
  /** go to this page first */
  route?: string;
  /** only for people who have this permission */
  perm?: string;
};
export type Flow = { key: string; title: string; blurb: string; minutes: number; steps: Step[]; practice?: boolean; perm?: string };

export type Who = { role: string; can: (p: string) => boolean };
const lead = (w: Who) => ["owner", "admin", "manager"].includes(w.role);

/** The tour: only the basics, different for sales reps and for owners and managers. */
function tour(w: Who): Step[] {
  const welcome: Step = { route: "/app", title: "Welcome to CRM Wala", body: lead(w)
    ? "A one-minute look at the few places you'll use most. Everything else can wait until you need it."
    : "A one-minute look at the few places you'll use every day. You can skip it and see it again from Help." };
  const end: Step = { target: "help, nav-more", title: "Help is always here", body: "Search the guide, ask a question, see this tour again, or take a short tutorial. Find it in the menu (More, on a phone)." };
  if (!lead(w)) return [
    welcome,
    { target: "do-this-next", optional: true, perm: "leads.read", title: "Do this next", body: "Your most urgent leads, with one clear next step for each. Start your day here." },
    { target: "nav-leads", perm: "leads.read", title: "Your leads", body: "Every enquiry given to you. Open one to call, WhatsApp and note what happened." },
    { target: "create", title: "Add anything", body: "Press + (or C on a computer) to add a lead, a to-do or a site visit in a few seconds." },
    { target: "search", title: "Find anything", body: "Type a name, phone number or project to jump straight to it." },
    { target: "nav-tasks", perm: "tasks.read", title: "Today's Plan", body: "Today's follow-ups and to-dos. The number shows what's due." },
    { target: "check-in", optional: true, title: "Check in", body: "Press this when you start work, and again when you leave." },
    end,
  ];
  return [
    welcome,
    { target: "do-this-next", optional: true, perm: "leads.read", title: "What needs doing", body: "The leads that need someone now, with the next step for each. Switch between the team and just you." },
    { target: "nav-leads", perm: "leads.read", title: "All Leads", body: "Every enquiry from 99acres, your website, WhatsApp and your team, with who handles it." },
    { target: "nav-projects", perm: "projects.read", title: "Projects", body: "Your societies, towers and flats, with what's free, held and sold." },
    { target: "create", title: "Add anything", body: "Press + (or C on a computer) to add a lead, a project, a to-do or a visit." },
    { target: "nav-settings, nav-more", title: "Settings", body: w.role === "owner"
      ? "Invite your team, decide who gets new leads, set the look for everyone, and choose the training your reps must finish."
      : "Your profile, notifications and, depending on your role, the team's settings." },
    end,
  ];
}

const FLOWS: Record<string, (w: Who) => Omit<Flow, "key">> = {
  tour: (w) => ({ title: "Tour of the basics", blurb: "Where things are, in one minute.", minutes: 1, steps: tour(w) }),
  leads: () => ({
    title: "Find a lead and add one", blurb: "Open a lead, see its buttons, then practise adding one. Nothing is saved.", minutes: 2, practice: true, perm: "leads.read",
    steps: [
      { target: "nav-leads", click: true, title: "Open All Leads", body: "Press All Leads in the menu." },
      { target: "list-search", title: "Search", body: "Type part of a name or phone number here to find a buyer fast." },
      { target: "list-row", click: true, optional: true, title: "Open a lead", body: "Press the first lead to open it." },
      { target: "record-actions", optional: true, title: "Everything for this buyer", body: "The three dots have Create visit, Send shortlist, Convert and more; the blue Stage button moves the buyer along. Call and Reply on WhatsApp are the big buttons in the header. Don't press them now." },
      { target: "lead-next, record-side", optional: true, title: "The next step", body: "Do this next, in green, tells you what to do with this buyer. Their contact details, requirements and next follow-up are in the cards beside it. Edit details changes them." },
      { target: "lead-close", click: true, optional: true, title: "Close the lead", body: "Press ✕ at the top right to go back to the list." },
      { target: "create", click: true, perm: "leads.create", title: "Now add a lead", body: "Press + to open the create menu." },
      { target: "create-lead", click: true, perm: "leads.create", title: "Choose Lead", body: "Press Lead." },
      { target: "dialog", practice: true, perm: "leads.create", title: "Practise", body: "Fill it in as if a buyer just called, then press Create lead. This is practice: nothing will be saved." },
    ],
  }),
  day: () => ({
    title: "Plan your day", blurb: "Today's Plan, and practise adding a to-do. Nothing is saved.", minutes: 1, practice: true, perm: "tasks.read",
    steps: [
      { target: "nav-tasks", click: true, title: "Open Today's Plan", body: "Press Today's Plan in the menu." },
      { target: "tasks-summary", title: "Your day at a glance", body: "What's overdue, due today and coming up. Clear the red ones first." },
      { target: "tasks-list", optional: true, title: "Work the board", body: "Your day as a board. Tasks marked Mandatory come from the owner: press Start when you begin and Done when you finish. They can't be deleted, and one not done today counts as missed." },
      { target: "create", click: true, perm: "tasks.create", title: "Add a to-do", body: "Press + to open the create menu." },
      { target: "create-task", click: true, perm: "tasks.create", title: "Choose To-do", body: "Press the to-do option." },
      { target: "dialog", practice: true, perm: "tasks.create", title: "Practise", body: "Give it a title and a due date, then save. This is practice: nothing will be saved." },
    ],
  }),
};

export const WALKTHROUGHS = ["leads", "day"] as const;

export function getFlow(key: string, w: Who): Flow | null {
  const make = FLOWS[key];
  if (!make) return null;
  const f = make(w);
  return { key, ...f, steps: f.steps.filter((s) => !s.perm || w.can(s.perm)) };
}
