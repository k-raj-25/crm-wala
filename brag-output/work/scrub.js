// Runs in the page before each screenshot: swaps names, phones and brands for fictional stand-ins.
(() => {
  if (![...document.querySelectorAll('nav a, aside a')].some((a) => a.textContent.trim() === 'Rentals')) { const m = [...document.querySelectorAll('button')].find((b) => /^more/i.test(b.textContent.trim())); if (m) m.click(); }
  const MAP = [
    ["M3M Urbana Business Park", "Lakeview Business Park"], ["Ireo Victory Valley", "Palm Grove"], ["Godrej Aria", "Sunrise Heights"],
    ["Godrej", "Sunrise Group"], ["Ireo", "Palm Group"], ["M3M", "Lakeview"], ["RealtyXPO", "Sunrise Realty"],
    ["Darkstar", "Meera Iyer"], ["आकाश गुप्ता", "रीना शर्मा"], ["आकाश", "रीना"], ["Jack Reacher", "Arjun Malhotra"], ["Kamal Rajput", "Kabir Anand"],
    ["Naina Saxena", "Ishita Rao"], ["Yash Thakur", "Vivaan Shah"], ["Rohan Bose", "Rohan Desai"], ["Leena George", "Tara Menon"],
    ["Hrithik Sen", "Dev Khanna"], ["Eshan Kapoor", "Aditya Bhatt"], ["Fatima Sheikh", "Zoya Khan"],
    ["Call Meera Iyer now", "Call Meera now"], ["Call Jack", "Call Arjun"], ["Call Kamal", "Call Kabir"], ["Naina", "Ishita"], ["Yash", "Vivaan"],
    ["Leena", "Tara"], ["Hrithik", "Dev"], ["Eshan", "Aditya"], ["Fatima", "Zoya"],
  ];
  const INITIALS = { D: "MI", "आग": "री", JR: "AM", KR: "KA", NS: "IR", YT: "VS", RB: "RD", LG: "TM", HS: "DK", EK: "AB", FS: "ZK" };
  let n = 0; const phone = () => `+91 98${String(10000 + ((n++ * 7919) % 89999)).padStart(5, "0").slice(0, 3)} ${String(40000 + ((n * 3571) % 59999))}`;
  const fix = (s) => { for (const [a, b] of MAP) s = s.split(a).join(b); return s.replace(/\+91[\s-]?\d{5}[\s-]?\d{5}/g, phone).replace(/\b\d{10}\b/g, "98100 23456"); };
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const nodes = []; while (w.nextNode()) nodes.push(w.currentNode);
  for (const t of nodes) {
    const v = t.nodeValue, tr = v.trim();
    if (INITIALS[tr] && t.parentElement && t.parentElement.closest("tr, li, a, div") && t.parentElement.getBoundingClientRect().width < 60) { t.nodeValue = v.replace(tr, INITIALS[tr]); continue; }
    const f = fix(v); if (f !== v) t.nodeValue = f;
  }
  document.querySelectorAll("input, textarea").forEach((i) => { const f = fix(i.value); if (f !== i.value) i.value = f; });
  document.querySelectorAll("nextjs-portal").forEach((e) => e.remove());
  // the workspace logo in the sidebar is the real company's; use plain initials
  document.querySelectorAll("img").forEach((img) => { const r = img.getBoundingClientRect(); if (r.left < 80 && r.top > 900 && r.width < 50) img.style.visibility = "hidden"; });
  // a project card with a film-poster cover: drop it
  document.querySelectorAll("a, article, div").forEach((c) => { if (c.textContent.trim().startsWith("Ready to move") && c.textContent.includes("ROF Amaltas") && c.getBoundingClientRect().width < 420) c.remove(); });
  // test chat history on the AI page
  const HIST = ["Which flats are vacant in Palm Grove?", "Remind me to follow up tomorrow at 11", "Log a call: interested, call back Monday", "Show leads not called in 3 days", "Hot leads in Sector 67", "Who has site visits this week?", "3 BHK buyers under ₹2 Cr", "Hold 704 for Tara Menon"];
  let h = 0; document.querySelectorAll("button, a, li, div").forEach((b) => { if (b.children.length <= 1 && /^(hey|hi|tell me (which|all) the flats|tell me which flats)/i.test(b.textContent.trim()) && b.getBoundingClientRect().left < 600) b.textContent = HIST[h++ % HIST.length]; });
  return "ok";
})()
