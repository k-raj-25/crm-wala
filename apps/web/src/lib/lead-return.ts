/** The lead you left through its quick-action bar, so the property pages can offer the way back and the lead reopens on the
 *  same tab, at the same place. Kept per browser tab; gone once you open any page other than that lead and the property pages. */
export type LeadReturn = { id: string; name: string; tab: string; y: number; /** where the lead was open: its own page, or the window over a list */ href: string };

const KEY = "crm-lead-return";

export const leadReturn = {
  // an entry saved before `href` existed was always left from the full page
  get(): LeadReturn | null { try { const r = JSON.parse(sessionStorage.getItem(KEY) ?? "null"); return r && { href: `/app/leads/${r.id}`, ...r }; } catch { return null; } },
  set(r: LeadReturn) { try { sessionStorage.setItem(KEY, JSON.stringify(r)); } catch {} },
  clear() { try { sessionStorage.removeItem(KEY); } catch {} },
};

/** What scrolls a lead: the window it is open in, or the page. */
export const leadScroller = () => document.querySelector("[data-lead-scroll]") ?? document.scrollingElement!;

/** The pages the bar opens (and the project pages inside them). */
export const isPropertyPage = (path: string) => /^\/app\/(projects|inventory|compare)(\/|$)/.test(path);
export const isLeadPage = (path: string) => /^\/app\/leads\/[^/]+/.test(path);
