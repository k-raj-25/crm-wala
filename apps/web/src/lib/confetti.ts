export async function celebrate() {
  if (typeof window === "undefined" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const confetti = (await import("canvas-confetti")).default;
  const end = Date.now() + 700;
  const colors = ["#4f46e5", "#7c74ff", "#10b981", "#f59e0b", "#ec4899"];
  (function frame() {
    confetti({ particleCount: 5, angle: 60, spread: 60, origin: { x: 0, y: 0.75 }, colors });
    confetti({ particleCount: 5, angle: 120, spread: 60, origin: { x: 1, y: 0.75 }, colors });
    if (Date.now() < end) requestAnimationFrame(frame);
  })();
}

/** A short confetti pop for a finished task: one burst from the bottom middle, gone in about a second and a half.
    Left out under the device's reduce-motion setting, like every other celebration. */
export async function taskConfetti() {
  if (typeof window === "undefined" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const confetti = (await import("canvas-confetti")).default;
  const colors = ["#10b981", "#34d399", "#4f46e5", "#f59e0b", "#ec4899", "#38bdf8"];
  const base = { origin: { x: 0.5, y: 0.9 }, colors, ticks: 160, zIndex: 85, disableForReducedMotion: true };
  confetti({ ...base, particleCount: 70, spread: 75, startVelocity: 48, scalar: 0.95 });
  confetti({ ...base, particleCount: 35, spread: 120, startVelocity: 32, scalar: 0.8 });
}
