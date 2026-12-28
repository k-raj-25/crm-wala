/** The lead you left through its quick-action bar, so the property pages can offer the way back and the lead reopens on the
 *  same tab, at the same place. Kept per browser tab; gone once you open any page other than that lead and the property pages. */
export type LeadReturn = { id: string; name: string; tab: string; y: number };

const KEY = "crm-lead-return";

export const leadReturn = {
  get(): LeadReturn | null { try { return JSON.parse(sessionStorage.getItem(KEY) ?? "null"); } catch { return null; } },
  set(r: LeadReturn) { try { sessionStorage.setItem(KEY, JSON.stringify(r)); } catch {} },
  clear() { try { sessionStorage.removeItem(KEY); } catch {} },
};

/** The pages the bar opens (and the project pages inside them). */
export const isPropertyPage = (path: string) => /^\/app\/(projects|inventory|compare)(\/|$)/.test(path);
export const isLeadPage = (path: string) => /^\/app\/leads\/[^/]+/.test(path);
