/**
 * Workflow Gallery Store.
 *
 * Fetches template workflows from `/{ROUTE_SLUG}/workflows/templates`
 * and loads them onto the ComfyUI canvas either replacing or appending.
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { getJson } from "@/api/client";
import { ROUTE_PREFIX } from "@/constants/brand";
import type { ComfyApp } from "@/types/comfy";
import { appendWorkflow, type SerializedWorkflow } from "./workflowAppend";

export interface WorkflowTemplate {
  id: string;
  filename: string;
  title: string;
  title_ru: string;
  description: string;
  description_ru: string;
  category: string;
  category_ru: string;
  badge: string;
}

function getHostApp(): ComfyApp | undefined {
  return (globalThis as unknown as { app?: ComfyApp }).app;
}

export const useWorkflowGalleryStore = defineStore("filWorkflowGallery", () => {
  const isOpen = ref(false);
  const templates = ref<WorkflowTemplate[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);

  async function fetchTemplates(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const data = await getJson<{ templates?: WorkflowTemplate[] }>(`${ROUTE_PREFIX}/workflows/templates`);
      templates.value = Array.isArray(data.templates) ? data.templates : [];
    } catch (err) {
      error.value = err instanceof Error ? err.message : String(err);
      console.warn("[FiL_Design_ImageMind] failed to fetch workflow templates:", err);
    } finally {
      loading.value = false;
    }
  }

  function openGallery(): void {
    isOpen.value = true;
    void fetchTemplates();
  }

  function closeGallery(): void {
    isOpen.value = false;
  }

  async function loadTemplate(id: string, mode: "replace" | "append" = "replace"): Promise<boolean> {
    const app = getHostApp();
    if (!app || typeof app.loadGraphData !== "function") {
      alert("ComfyUI app instance is not available.");
      return false;
    }

    try {
      const workflowData = await getJson<SerializedWorkflow>(`${ROUTE_PREFIX}/workflows/templates/${encodeURIComponent(id)}`);

      const graph = app.graph as { _nodes?: unknown[]; serialize?: () => SerializedWorkflow } | undefined;
      const existingNodes = graph?._nodes;

      if (mode === "replace") {
        if (Array.isArray(existingNodes) && existingNodes.length > 0) {
          const ok = confirm("Заменить текущий воркфлоу на холсте? Несохранённые изменения будут утеряны.");
          if (!ok) return false;
        }
        await app.loadGraphData(workflowData);
      } else {
        const current = graph?.serialize?.();
        if (!current) throw new Error("Cannot serialize the current workflow.");
        await app.loadGraphData(appendWorkflow(current, workflowData), false);
      }

      isOpen.value = false;
      return true;
    } catch (err) {
      console.error("[FiL_Design_ImageMind] failed to load workflow:", err);
      alert(`Failed to load workflow: ${err instanceof Error ? err.message : String(err)}`);
      return false;
    }
  }

  return {
    isOpen,
    templates,
    loading,
    error,
    fetchTemplates,
    openGallery,
    closeGallery,
    loadTemplate,
  };
});
