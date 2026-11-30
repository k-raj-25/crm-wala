const SYMBOLS: Record<string, string> = { INR: "₹", USD: "$", EUR: "€", GBP: "£", AUD: "A$", CAD: "C$", SGD: "S$", AED: "AED " };

/** The currencies a workspace can pick in Settings. */
export const CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "AUD", "CAD"] as const;

let current = "INR";
/** Sets the workspace currency every amount uses when no currency is passed. The app shell calls it with the workspace's currency. */
export function setCurrency(c: string | null | undefined) { if (c && /^[A-Za-z]{3}$/.test(c)) current = c.toUpperCase(); }
/** The workspace currency (INR until the app shell sets it). */
export const getCurrency = () => current;
/** "₹", "$", "AED": for labels like "Price (₹)". */
export const currencySymbol = (currency: string = current) => (SYMBOLS[currency] ?? currency + " ").trim();

/** Swaps the "(₹)" in a static label for the workspace currency: "Budget from (₹)" -> "Budget from ($)". */
export const moneyLabel = (label: string) => label.replace("(₹)", `(${currencySymbol()})`);

/** Full currency amount, e.g. ₹18,50,000 (Indian grouping for INR, 1,850,000 for others). */
export function formatMoney(value: number | string | null | undefined, currency: string = current, opts: { decimals?: number } = {}) {
  const n = Number(value ?? 0);
  const locale = currency === "INR" ? "en-IN" : "en-US";
  return `${SYMBOLS[currency] ?? currency + " "}${n.toLocaleString(locale, { maximumFractionDigits: opts.decimals ?? 0, minimumFractionDigits: opts.decimals ?? 0 })}`;
}

/** Compact amount: ₹18.5L, ₹2.4Cr, $1.2M. With `exact`, falls back to the full figure whenever the short form would round the value. */
export function formatMoneyCompact(value: number | string | null | undefined, currency: string = current, opts: { exact?: boolean } = {}): string {
  const n = Number(value ?? 0);
  if (opts.exact) {
    const short: string = formatMoneyCompact(n, currency);
    const m = /([\d.]+)(Cr|L|K|M|B)?$/.exec(short);
    const unit = ({ Cr: 1e7, L: 1e5, K: 1e3, M: 1e6, B: 1e9 } as Record<string, number>)[m?.[2] ?? ""] ?? 1;
    if (!m || Math.round(Number(m[1]) * unit * 100) !== Math.round(Math.abs(n) * 100)) return formatMoney(n, currency, { decimals: Number.isInteger(n) ? 0 : 2 });
    return short;
  }
  const sym = SYMBOLS[currency] ?? currency + " ";
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  const trim = (x: number) => x.toFixed(x >= 100 ? 0 : x >= 10 ? 1 : 2).replace(/\.0+$|(\.\d*[1-9])0+$/, "$1");
  if (currency === "INR") {
    if (abs >= 1e7) return `${sign}${sym}${trim(abs / 1e7)}Cr`;
    if (abs >= 1e5) return `${sign}${sym}${trim(abs / 1e5)}L`;
    if (abs >= 1e3) return `${sign}${sym}${trim(abs / 1e3)}K`;
    return `${sign}${sym}${Math.round(abs)}`;
  }
  if (abs >= 1e9) return `${sign}${sym}${trim(abs / 1e9)}B`;
  if (abs >= 1e6) return `${sign}${sym}${trim(abs / 1e6)}M`;
  if (abs >= 1e3) return `${sign}${sym}${trim(abs / 1e3)}K`;
  return `${sign}${sym}${Math.round(abs)}`;
}

/** Minor units (paise/cents) → major, for billing amounts. */
export const fromMinor = (v: number | null | undefined) => (v ?? 0) / 100;

export function formatNumber(n: number | null | undefined) {
  return (n ?? 0).toLocaleString("en-IN");
}

export function formatPercent(n: number | null | undefined, digits = 1) {
  return `${(n ?? 0).toFixed(digits).replace(/\.0+$/, "")}%`;
}

export function initials(name: string | null | undefined) {
  if (!name) return "?";
  const parts = name.replace(/^(dr|mr|mrs|ms)\.?\s+/i, "").trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase() || "?";
}

export function timeAgo(iso: string | Date | null | undefined, now = new Date()) {
  if (!iso) return "—";
  const d = typeof iso === "string" ? new Date(iso) : iso;
  const s = Math.round((now.getTime() - d.getTime()) / 1000);
  const future = s < 0;
  const a = Math.abs(s);
  const unit = a < 60 ? "just now" : a < 3600 ? `${Math.floor(a / 60)}m` : a < 86400 ? `${Math.floor(a / 3600)}h` : a < 86400 * 30 ? `${Math.floor(a / 86400)}d` : a < 86400 * 365 ? `${Math.floor(a / (86400 * 30))}mo` : `${Math.floor(a / (86400 * 365))}y`;
  if (unit === "just now") return unit;
  return future ? `in ${unit}` : `${unit} ago`;
}

export function formatDate(iso: string | Date | null | undefined, style: "short" | "long" | "datetime" | "time" = "short", timeZone?: string) {
  if (!iso) return "—";
  const d = typeof iso === "string" ? new Date(iso) : iso;
  const base = { timeZone } as const;
  if (style === "time") return d.toLocaleTimeString("en-IN", { ...base, hour: "numeric", minute: "2-digit" });
  if (style === "datetime") return d.toLocaleString("en-IN", { ...base, day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  if (style === "long") return d.toLocaleDateString("en-IN", { ...base, weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return d.toLocaleDateString("en-IN", { ...base, day: "numeric", month: "short", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}

export function dayLabel(iso: string | Date) {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  const today = new Date();
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(today) - start(d)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (diff > 1 && diff < 7) return d.toLocaleDateString("en-IN", { weekday: "long" });
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "long", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
}

/** "2 days", "18 hours", "45 minutes" from seconds. */
export function humanDuration(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  if (s >= 86400) { const d = Math.floor(s / 86400); return `${d} day${d === 1 ? "" : "s"}`; }
  if (s >= 3600) { const h = Math.floor(s / 3600); return `${h} hour${h === 1 ? "" : "s"}`; }
  const m = Math.max(1, Math.floor(s / 60));
  return `${m} minute${m === 1 ? "" : "s"}`;
}


/** Keeps only what an amount can hold: digits and one dot, at most 2 decimals. `"₹ 12,34,567.505"` -> `"1234567.50"`. */
export function cleanAmount(v: string): string {
  const t = v.replace(/[^\d.]/g, "");
  const i = t.indexOf(".");
  if (i < 0) return t.replace(/^0+(?=\d)/, "");
  return `${t.slice(0, i).replace(/^0+(?=\d)/, "") || "0"}.${t.slice(i + 1).replace(/\./g, "").slice(0, 2)}`;
}

/** Raw digits -> Indian grouping, keeping a typed trailing dot or decimals: `"1234567.5"` -> `"12,34,567.5"`. Never rounds. */
export function groupIndian(raw: string): string {
  const [int, dec] = raw.split(".");
  const g = int.length > 3 ? `${int.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",")},${int.slice(-3)}` : int;
  return dec === undefined ? g : `${g}.${dec}`;
}

/** Raw digits -> 1,234,567.5 grouping (for every currency but INR). Never rounds. */
export function groupThousands(raw: string): string {
  const [int, dec] = raw.split(".");
  const g = int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return dec === undefined ? g : `${g}.${dec}`;
}

/** Commas the way the currency writes them: Indian (12,34,567) for INR, international (1,234,567) for the rest. */
export const groupAmount = (raw: string, currency: string = current) => (currency === "INR" ? groupIndian(raw) : groupThousands(raw));

const ONES = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"];
const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

function under1000(n: number): string {
  const out: string[] = [];
  if (n >= 100) { out.push(`${ONES[Math.floor(n / 100)]} Hundred`); n %= 100; }
  if (n >= 20) out.push(TENS[Math.floor(n / 10)] + (n % 10 ? `-${ONES[n % 10]}` : ""));
  else if (n > 0) out.push(ONES[n]);
  return out.join(" ");
}

/** Whole number in words. Indian: Crore / Lakh / Thousand; international: Trillion / Billion / Million / Thousand. Works on bigint so huge amounts never lose digits. */
export function numberToWords(n: bigint, indian: boolean): string {
  if (n === 0n) return "Zero";
  const out: string[] = [];
  if (indian) {
    const crore = n / 10000000n; n %= 10000000n;
    if (crore > 0n) out.push(`${numberToWords(crore, true)} Crore`);
    const lakh = n / 100000n; n %= 100000n;
    if (lakh > 0n) out.push(`${under1000(Number(lakh))} Lakh`);
    const th = n / 1000n; n %= 1000n;
    if (th > 0n) out.push(`${under1000(Number(th))} Thousand`);
    if (n > 0n) out.push(under1000(Number(n)));
    return out.join(" ");
  }
  const scales: [bigint, string][] = [[1000000000000n, "Trillion"], [1000000000n, "Billion"], [1000000n, "Million"], [1000n, "Thousand"]];
  for (const [size, name] of scales) {
    if (n >= size) {
      const q = n / size; n %= size;
      out.push(`${q >= 1000n ? numberToWords(q, false) : under1000(Number(q))} ${name}`);
    }
  }
  if (n > 0n) out.push(under1000(Number(n)));
  return out.join(" ");
}

const NAMES: Record<string, [string, string, string, string]> = {
  // currency: [one, many, minor one, minor many]
  INR: ["Rupee", "Rupees", "Paisa", "Paise"],
  USD: ["US Dollar", "US Dollars", "Cent", "Cents"],
  EUR: ["Euro", "Euros", "Cent", "Cents"],
  GBP: ["Pound", "Pounds", "Penny", "Pence"],
  AED: ["Dirham", "Dirhams", "Fil", "Fils"],
  SGD: ["Singapore Dollar", "Singapore Dollars", "Cent", "Cents"],
  AUD: ["Australian Dollar", "Australian Dollars", "Cent", "Cents"],
  CAD: ["Canadian Dollar", "Canadian Dollars", "Cent", "Cents"],
};

/** An amount the way a cheque writes it: `2500000, "INR"` -> "Twenty-Five Lakh Rupees Only", `1250000.5, "USD"` -> "One Million Two Hundred Fifty Thousand US Dollars and Fifty Cents Only".
 *  Indian numbering for INR, international for the rest. Empty for a blank or unreadable amount. */
export function amountInWords(value: number | string | null | undefined, currency: string = current): string {
  const raw = cleanAmount(String(value ?? ""));
  if (!raw || raw === ".") return "";
  const [int, dec = ""] = raw.split(".");
  const whole = BigInt(int || "0");
  const minor = Number((dec + "00").slice(0, 2));
  const [one, many, minorOne, minorMany] = NAMES[currency] ?? [currency, currency, "", ""];
  const indian = currency === "INR";
  const parts: string[] = [];
  if (whole > 0n || minor === 0) parts.push(`${numberToWords(whole, indian)} ${whole === 1n ? one : many}`);
  if (minor > 0 && minorMany) parts.push(`${numberToWords(BigInt(minor), indian)} ${minor === 1 ? minorOne : minorMany}`);
  else if (minor > 0) parts[0] = `${numberToWords(whole, indian)} point ${String(dec.slice(0, 2)).split("").map((d) => ONES[Number(d)]).join(" ")} ${many}`;
  return `${parts.join(" and ")} Only`;
}
