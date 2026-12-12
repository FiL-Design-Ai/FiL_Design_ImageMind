import { computed, ref, watch } from "vue";
import { postJson } from "@/api/client";
import { ROUTE_PREFIX } from "@/constants/brand";

type Source = { field: string; photo: boolean; quote: string };
type Issue = { kind: "hands" | "gesture" | "view" | "implant" | "skin_garment"; fields: Source[] };
type Effect = "off" | "same" | "format" | "changed";
export type SceneEffects = {
  agent: Effect;
  focus: Effect;
  textures: { field: string; quote: string }[];
};
export type SceneOptions = Record<string, string | number>;
type Query = { scene_map: string; agent: string; focus: string; options?: SceneOptions };

export function sourceKey(source: Source) {
  return source.photo ? "photo:" + source.field : source.field;
}

export function useSceneConflicts(query: () => Query | null) {
  const issues = ref<Issue[]>([]);
  const effects = ref<SceneEffects>();
  const status = ref<"idle" | "checking" | "ready" | "error">("idle");
  const retry = ref(0);
  watch([query, retry], ([body], _, onCleanup) => {
    issues.value = [];
    effects.value = undefined;
    status.value = body ? "checking" : "idle";
    if (!body) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const result = await postJson<{ issues: Issue[]; effects?: SceneEffects }>(ROUTE_PREFIX + "/scanner/conflicts", body);
        if (!active) return;
        issues.value = result.issues;
        effects.value = result.effects;
        status.value = "ready";
      } catch {
        if (active) status.value = "error";
      }
    }, 180);
    onCleanup(() => { active = false; clearTimeout(timer); });
  }, { immediate: true });

  const marked = computed(() => new Set(issues.value.flatMap(i => i.fields.map(sourceKey))));
  return { issues, effects, marked, status, retry };
}

export function focusSource(editor: HTMLDetailsElement | undefined, source: Source) {
  if (!editor) return;
  const input = Array.from(editor.querySelectorAll<HTMLTextAreaElement | HTMLSelectElement>(":is(textarea, select)[data-map-field]"))
    .find(el => el.dataset.mapField === sourceKey(source));
  if (!input) return;
  editor.open = true;
  const detail = input.closest("details");
  if (detail) detail.open = true;
  input.focus({ preventScroll: true });
  if (input instanceof HTMLTextAreaElement) {
    const start = input.value.toLowerCase().indexOf(source.quote.toLowerCase());
    if (start >= 0) input.setSelectionRange(start, start + source.quote.length);
  }
  // The graph can be zoomed and the bottom of the editor can extend
  // past the canvas. Put the target near the top, in unscaled CSS pixels.
  requestAnimationFrame(() => {
    if (document.activeElement !== input) return;
    editor.style.removeProperty("--map-reveal");
    const bounds = editor.getBoundingClientRect();
    const scale = bounds.height / editor.offsetHeight || 1;
    const row = input.closest("label") ?? input;
    const header = editor.querySelector(":scope > summary") as HTMLElement | null;
    const top = editor.scrollTop + (row.getBoundingClientRect().top - bounds.top) / scale - (header?.offsetHeight ?? 0) - 8;
    // Allow even the last field to scroll up while editing it.
    const missing = top - (editor.scrollHeight - editor.clientHeight);
    if (missing > 0) editor.style.setProperty("--map-reveal", Math.ceil(missing) + "px");
    editor.scrollTop = top;
    input.scrollIntoView({ block: "nearest" });
  });
}
