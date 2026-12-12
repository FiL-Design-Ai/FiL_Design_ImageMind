import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import ScannerEvidenceFields from "@/components/widgets/opticScanner/ScannerEvidenceFields.vue";
import { focusSource } from "@/components/widgets/opticScanner/useSceneConflicts";

vi.mock("@/composables/useI18n", () => ({
  useI18n: () => ({ t: (_key: string, fallback: string) => fallback }),
}));

const source = { sha256: "unchanged" };
const scene = { schema_version: 3, width: 768, height: 1376, elements: [], overlaps: [] };

describe("ScannerEvidenceFields.vue", () => {
  it("edits optional skin and portrait fields on an older V3 map", async () => {
    const wrapper = mount(ScannerEvidenceFields, {
      props: {
        value: JSON.stringify({ scene, source }),
        marked: new Set(["skin_hardware.overlay", "portrait.gaze"]),
      },
    });
    const overlay = wrapper.get('textarea[data-map-field="skin_hardware.overlay"]');
    expect(overlay.classes()).toContain("map-warn");
    await overlay.trigger("focus");
    await overlay.setValue("  A narrow brace crosses bare skin.  ");
    expect(wrapper.emitted("select")).toEqual([["skin_hardware.overlay"]]);
    const updated = JSON.parse(String(wrapper.emitted("change")?.[0]?.[0]));
    expect(updated).toEqual({ scene: { ...scene, skin_hardware: { overlay: "A narrow brace crosses bare skin." } }, source });

    await wrapper.setProps({ value: JSON.stringify(updated) });
    await wrapper.get('textarea[data-map-field="portrait.gaze"]').setValue("She looks to frame left.");
    expect(JSON.parse(String(wrapper.emitted("change")?.[1]?.[0])).scene.portrait).toEqual({
      gaze: "She looks to frame left.",
    });
  });

  it("retains eye details only for compatible states and can clear an eye", async () => {
    const wrapper = mount(ScannerEvidenceFields, {
      props: {
        value: JSON.stringify({ scene: { ...scene, portrait: { left_eye: { state: "open", iris: "olive green" } } }, source }),
        marked: new Set<string>(),
      },
    });
    const select = wrapper.get('select[data-map-field="portrait.left_eye"]');
    const fieldset = wrapper.get("fieldset");
    async function applyLastChange() {
      const value = String(wrapper.emitted("change")?.at(-1)?.[0]);
      await wrapper.setProps({ value });
      return JSON.parse(value).scene.portrait.left_eye;
    }

    await select.setValue("narrow");
    expect(await applyLastChange()).toEqual({ state: "narrow", iris: "olive green", covering: null });
    expect(fieldset.get("input").element.value).toBe("olive green");

    await select.setValue("covered");
    expect(await applyLastChange()).toEqual({ state: "covered", iris: null, covering: null });
    await fieldset.get("input").setValue(" a dark plate ");
    expect(await applyLastChange()).toEqual({ state: "covered", iris: null, covering: "a dark plate" });

    await select.setValue("closed");
    expect(await applyLastChange()).toEqual({ state: "closed", iris: null, covering: null });
    expect(fieldset.find("input").exists()).toBe(false);
    await select.setValue("");
    expect(await applyLastChange()).toBeNull();
  });

  it("focuses an eye state from a conflict and opens its section", () => {
    const editor = document.createElement("details");
    document.body.appendChild(editor);
    const wrapper = mount(ScannerEvidenceFields, {
      attachTo: editor,
      props: { value: JSON.stringify({ scene, source }), marked: new Set(["portrait.right_eye"]) },
    });
    const frame = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(0);
    try {
      focusSource(editor, { field: "portrait.right_eye", photo: false, quote: "covered" });
      const input = wrapper.get('select[data-map-field="portrait.right_eye"]');
      expect(document.activeElement).toBe(input.element);
      expect(input.classes()).toContain("map-warn");
      expect(input.element.closest("details")?.open).toBe(true);
      expect(editor.open).toBe(true);
      expect(wrapper.emitted("select")).toEqual([["portrait.right_eye"]]);
    } finally {
      frame.mockRestore();
      wrapper.unmount();
      editor.remove();
    }
  });
});
