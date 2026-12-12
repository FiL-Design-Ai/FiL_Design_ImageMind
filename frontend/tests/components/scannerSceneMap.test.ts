import { mount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { postJson } from "@/api/client";
import ScannerSceneMap from "@/components/widgets/opticScanner/ScannerSceneMap.vue";

vi.mock("@/api/client", () => ({ postJson: vi.fn() }));
vi.mock("@/composables/useI18n", () => ({
  useI18n: () => ({ t: (_key: string, fallback: string) => fallback }),
}));

it.each([false, true])("shows the two skin and clothing claims and opens their sources (photo: %s)", async photo => {
  const recess = "A ribbed cylinder sits below the edges of an opening in bare skin.";
  const rendering = "A cutout in the clothing reveals the ribbed cylinder.";
  const observation = photo ? "The black suit has shoulder straps." : rendering;
  const garmentField = "elements.suit.appearance";
  const sceneMap = JSON.stringify({
    scene: {
      schema_version: 3, width: 832, height: 1248, overlaps: [],
      elements: [{ id: "suit", kind: "garment", appearance: observation }],
      skin_hardware: { recess },
    },
    photographic_treatments: photo ? {
      [garmentField]: { observation, rendering, basis: "An edge." },
    } : undefined,
  });
  vi.mocked(postJson).mockResolvedValueOnce({
    issues: [{ kind: "skin_garment", fields: [
      { field: "skin_hardware.recess", quote: recess, photo: false },
      { field: garmentField, quote: rendering, photo },
    ] }],
  });
  const wrapper = mount(ScannerSceneMap, {
    attachTo: document.body,
    props: { value: sceneMap, previous: "", fragments: [], agent: "Raw Realism", focus: "None" },
  });
  const frame = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(0);
  try {
    await vi.waitFor(() => expect(wrapper.get(".map-issue-title").text()).toContain(
      "Mechanism in a skin opening or a clothing cutout?",
    ));
    const buttons = wrapper.findAll(".map-issue button");
    expect(buttons).toHaveLength(2);
    expect(buttons[0]!.text()).toContain("Hardware inside the opening");
    expect(buttons[0]!.text()).toContain(recess);
    expect(buttons[1]!.text()).toContain(rendering);

    await buttons[0]!.trigger("click");
    const skin = wrapper.get<HTMLTextAreaElement>('textarea[data-map-field="skin_hardware.recess"]');
    expect(document.activeElement).toBe(skin.element);
    expect(skin.element.closest("details")?.open).toBe(true);
    expect(skin.element.selectionEnd).toBe(recess.length);
    expect(skin.classes()).toContain("map-warn");

    await buttons[1]!.trigger("click");
    const garmentAddress = (photo ? "photo:" : "") + garmentField;
    const garment = wrapper.get<HTMLTextAreaElement>(`textarea[data-map-field="${garmentAddress}"]`);
    expect(document.activeElement).toBe(garment.element);
    expect(garment.element.closest("details")?.open).toBe(true);
    expect(garment.element.selectionEnd).toBe(rendering.length);
    expect(garment.classes()).toContain("map-warn");
    expect(wrapper.get<HTMLDetailsElement>(".scene-map-editor").element.open).toBe(true);
    expect(wrapper.emitted("change")).toBeUndefined();
  } finally {
    frame.mockRestore();
    wrapper.unmount();
  }
});
