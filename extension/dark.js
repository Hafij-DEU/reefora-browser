// SPDX-License-Identifier: GPL-3.0-only
// Comes with dark.css, only on pages that should be dark. A page that is dark
// by itself is left as it is.
(() => {
  const root = () => document.documentElement;
  delete root()?.dataset.astraOff;

  /** 0 to 255, or null if one can see through it. */
  function lightness(color) {
    const n = color.match(/[\d.]+/g)?.map(Number);
    if (!n || (n[3] ?? 1) < 0.5) return null;
    return 0.299 * n[0] + 0.587 * n[1] + 0.114 * n[2];
  }

  function looksDark() {
    const points = [[0.5, 0.1], [0.05, 0.5], [0.5, 0.5], [0.5, 0.9], [0.95, 0.5]];
    let dark = 0;
    for (const [x, y] of points) {
      let light = null;
      let e = document.elementFromPoint(innerWidth * x, innerHeight * y) ?? document.body;
      for (; e && light === null; e = e.parentElement ?? e.getRootNode().host) {
        light = lightness(getComputedStyle(e).backgroundColor);
      }
      if (document.body) light ??= lightness(getComputedStyle(document.body).backgroundColor);
      light ??= getComputedStyle(root()).colorScheme.includes("dark") && matchMedia("(prefers-color-scheme: dark)").matches ? 0 : 255;
      dark += light < 100 ? 1 : 0;
    }
    return dark > points.length / 2;
  }

  function checkDark() {
    // Frames follow the page they are in, which turns them back.
    if (self !== top || !root()) return;
    // dark.css sets the background, so look without it. Nothing is painted in between.
    root().dataset.astraLight = "";
    if (!looksDark()) delete root().dataset.astraLight;
  }
  if (self === top) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", checkDark, { once: true });
    else checkDark();
    addEventListener("load", checkDark, { once: true });
  }
})();
