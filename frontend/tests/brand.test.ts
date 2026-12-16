import { describe, it, expect } from "vitest";
import { FIL_PALETTE, applyFilTheme, injectFilBrandVars } from "@/styles/brand";

describe("FIL_PALETTE", () => {
  it("exposes the brand accent color", () => {
    expect(FIL_PALETTE.accent).toBe("#f08a45");
  });

  it("injects :root CSS variables exactly once", () => {
    injectFilBrandVars();
    injectFilBrandVars();
    const style = document.getElementById("fil-brand-vars");
    expect(style).not.toBeNull();
    expect(style?.textContent).toContain("--fil-accent:#f08a45");
  });
});

/**
 * A theme used to be a palette and nothing more, so a theme whose whole point is
 * a different *shape* (Pixaroma: flat, opaque, hairline-bordered, no blur) came
 * out as the default glass panel wearing an orange accent. These pin the two
 * halves of the fix: the surface tokens travel with the palette, and they leave
 * again when the theme does.
 */
describe("Default only", () => {
  it.each(["Fallout", "pipboy", "unknown"])("ignores saved theme %s", value => {
    document.documentElement.setAttribute("data-fil-modern", "");
    try {
      injectFilBrandVars();
      applyFilTheme(value);
      expect(document.documentElement.dataset.filTheme).toBe("default");
      expect(document.getElementById("fil-theme-vars")?.textContent).toContain("--fil-ui-accent:#a4fe1b");
    } finally {
      document.documentElement.removeAttribute("data-fil-modern");
      applyFilTheme("default");
    }
  });
});

describe("the mid-drag blur switch", () => {
  it("out-specifies a theme's own backdrop-filter and is emitted last", () => {
    injectFilBrandVars();
    applyFilTheme("default");

    const perf = document.getElementById("fil-perf");
    expect(perf?.textContent).toContain("backdrop-filter:none !important");
    // Doubled attribute: a single one ties with `[data-fil-theme="…"]`.
    expect(perf?.textContent).toContain(
      ':root[data-fil-canvas-moving][data-fil-canvas-moving] .fil-node-shell [class$="-root"]',
    );

    const tags = [...document.head.querySelectorAll("style[id^='fil-']")].map((el) => el.id);
    expect(tags.indexOf("fil-perf")).toBeGreaterThan(tags.indexOf("fil-theme-effects"));
  });
});
