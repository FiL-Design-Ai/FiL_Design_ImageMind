import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import ProviderLoader from "@/components/nodes/ProviderLoader.vue";
import { providerApi } from "@/api/client";

let wrapper: VueWrapper | null = null;

beforeEach(() => {
  setActivePinia(createPinia());
  vi.spyOn(providerApi, "loadModels").mockResolvedValue({
    models: [],
    status: "offline",
    message: "Ollama is not running",
  });
  vi.spyOn(providerApi, "listProviders").mockResolvedValue({ providers: {} });
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  vi.restoreAllMocks();
});

describe("ProviderLoader status", () => {
  it("shows the model-list failure instead of a fresh-cache message", async () => {
    wrapper = mount(ProviderLoader, {
      props: {
        state: {
          nodeState: { provider: "ollama", model: "(loading...)" },
          initialValues: {},
          ui: {},
        },
      },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("Ollama is not running");
    expect(wrapper.text()).not.toContain("Models updated");
    expect(wrapper.find('[role="switch"]').exists()).toBe(true);
  });

  it("does not offer unload for local servers without a supported unload API", async () => {
    wrapper = mount(ProviderLoader, {
      props: {
        state: {
          nodeState: { provider: "vllm", model: "smoke-model" },
          initialValues: {},
          ui: {},
        },
      },
    });
    await flushPromises();

    expect(wrapper.find('[role="switch"]').exists()).toBe(false);
  });
});
