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

describe("ProviderLoader model details", () => {
  it.each([
    [true, ["krea2/model.safetensors"], true],
    [false, ["krea2/model.safetensors"], false],
    [true, ["krea2/model.safetensors", "KREA2/model.safetensors"], false],
  ] as const)("matches only unambiguous Windows metadata (%s, %j)", async (windows, models, visible) => {
    const model = "Krea2/model.safetensors";
    vi.mocked(providerApi.loadModels).mockResolvedValue({
      models: [...models], windows_paths: windows, status: "available", vision_models: [...models],
    });
    wrapper = mount(ProviderLoader, {
      props: { state: { nodeState: { provider: "comfy_local", model }, initialValues: {}, ui: {} } },
    });
    await flushPromises();
    expect(wrapper.find('[data-model-fact="vision"]').exists()).toBe(visible);
    expect(wrapper.get(".model-name").text()).toBe(model);
  });

  it("shows the catalogue capabilities and disk size for a saved Qwen3-VL checkpoint", async () => {
    const model = "qwen/qwen3vl_4b_int8.safetensors";
    vi.mocked(providerApi.loadModels).mockResolvedValue({
      models: [model],
      vision_models: [model],
      model_sizes_bytes: { [model]: 4.25 * 1024 ** 3 },
      status: "available",
    });
    wrapper = mount(ProviderLoader, {
      props: {
        state: {
          nodeState: { provider: "comfy_local", model: model.replace("/", "\\") },
          initialValues: {},
          ui: {},
        },
      },
    });
    await flushPromises();

    expect(wrapper.get('.provider-logo').attributes("data-provider")).toBe("comfy_local");
    const facts = wrapper.findAll(".provider-model-facts [data-model-fact]");
    expect(facts.map((fact) => fact.attributes("data-model-fact"))).toEqual(["local", "vision", "format", "disk-size"]);
    expect(wrapper.get('[data-model-fact="disk-size"]').text()).toBe("4.25 GiB");
    expect(wrapper.text()).not.toContain("Models updated");
    expect(wrapper.get(".provider-badge").attributes("title")).toContain("Models updated");
  });

  it("loads model facts when a workflow restores its provider after mount", async () => {
    const model = "Krea2/model.safetensors";
    wrapper = mount(ProviderLoader, {
      props: { state: { nodeState: { provider: "ollama", model }, initialValues: {}, ui: {} } },
    });
    await flushPromises();
    vi.mocked(providerApi.loadModels).mockResolvedValue({ models: [model], vision_models: [model], status: "available" });
    await wrapper.setProps({ state: { nodeState: { provider: "comfy_local", model }, initialValues: {}, ui: {} } });
    await flushPromises();
    expect(wrapper.find('[data-model-fact="vision"]').exists()).toBe(true);
    expect(wrapper.get(".model-name").text()).toBe(model);
  });

  it("keeps the saved model name and omits unsupported facts", async () => {
    const model = "qwen3vl:8b";
    vi.mocked(providerApi.loadModels).mockResolvedValue({
      models: ["another-model"],
      vision_models: ["another-model"],
      audio_models: ["another-model"],
      status: "available",
    });
    wrapper = mount(ProviderLoader, {
      props: {
        state: {
          nodeState: { provider: "ollama", model },
          initialValues: {},
          ui: {},
        },
      },
    });
    await flushPromises();

    expect(wrapper.get(".model-name").text()).toBe(model);
    expect(wrapper.get(".provider-logo").attributes("data-provider")).toBe("ollama");
    expect(wrapper.find(".provider-model-facts").exists()).toBe(false);
  });
});
