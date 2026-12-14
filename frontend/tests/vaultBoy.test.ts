import { describe, expect, it } from "vitest";
import { NODE_IDS } from "../src/api/contracts";
import { fitPortrait, vaultSheets } from "../src/styles/panels/vaultBoy";

describe("Vault Boy displays", () => {
  it("maps every registered node exactly once to a four-by-two sheet", () => {
    const sheets = Object.values(vaultSheets);
    expect(sheets.every(sheet => sheet.length === 8)).toBe(true);
    expect(sheets.flat().sort()).toEqual([...NODE_IDS].sort());
  });

  it("centres a compact display and caps large ones", () => {
    expect(fitPortrait(300, 88, [])).toMatchObject({ x: 106, y: 0, size: 88 });
    expect(fitPortrait(400, 420, []).size).toBe(142);
  });

  it("avoids a long output even when port order changes", () => {
    const label = { left: 189, right: 288, top: 24, bottom: 36 };
    for (const top of [24, 84, 144]) {
      const box = fitPortrait(300, 163, [{ ...label, top, bottom: top + 12 }]);
      expect(box.size).toBeGreaterThanOrEqual(88);
      expect(box.y >= top + 12 || box.y + box.size <= top || box.x + box.size <= label.left).toBe(true);
    }
  });

  it("asks for a separate row when labels occupy the centre", () => {
    expect(fitPortrait(200, 88, [
      { left: 8, right: 96, top: 0, bottom: 88 },
      { left: 104, right: 192, top: 0, bottom: 88 },
    ]).size).toBe(0);
  });
});
