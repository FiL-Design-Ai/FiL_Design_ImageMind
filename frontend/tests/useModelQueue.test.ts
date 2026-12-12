import { effectScope, ref } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getJson } from "@/api/client";
import { useModelQueue } from "@/components/nodes/modelCycler/useModelQueue";
import type { FilNodeState } from "@/nodes2/filState";

vi.mock("@/api/client", () => ({ getJson: vi.fn() }));

function pendingModels() {
  let resolve!: (value: { models: string[] }) => void;
  const promise = new Promise<{ models: string[] }>((done) => { resolve = done; });
  vi.mocked(getJson).mockReturnValueOnce(promise);
  return (name: string) => resolve({ models: [name] });
}

describe("Model Cycler installed models", () => {
  const state = { nodeState: {}, ui: {} } as FilNodeState;
  let scope: ReturnType<typeof effectScope>;

  beforeEach(() => {
    scope = effectScope();
    vi.useFakeTimers();
    vi.mocked(getJson).mockReset();
  });

  afterEach(() => {
    scope.stop();
    vi.useRealTimers();
  });

  it("uses only the latest folder response even after switching back", async () => {
    const source = ref("Checkpoints");
    const queue = scope.run(() => useModelQueue(state, source))!;
    const resolveOld = pendingModels();
    const refresh = queue.refresh();
    const resolveDiffusion = pendingModels();
    source.value = "Diffusion Models";
    expect(queue.installedModels.value).toEqual([]);
    expect(queue.isRefreshing.value).toBe(false);
    const resolveCheckpoints = pendingModels();
    source.value = "Checkpoints";

    resolveCheckpoints("new-checkpoint");
    await Promise.resolve();
    resolveDiffusion("stale-diffusion");
    resolveOld("stale-checkpoint");
    await refresh;

    expect(queue.installedModels.value).toEqual(["new-checkpoint"]);
    expect(getJson).toHaveBeenNthCalledWith(2, expect.stringMatching(/\/diffusion_models$/));
    expect(getJson).toHaveBeenNthCalledWith(3, expect.stringMatching(/\/checkpoints$/));
  });

  it("lets only the current refresh clear its loading indicator", async () => {
    const queue = scope.run(() => useModelQueue(state, ref("Checkpoints")))!;
    const resolveFirst = pendingModels();
    const first = queue.refresh();
    resolveFirst("first");
    await first;

    const resolveSecond = pendingModels();
    const second = queue.refresh();
    await vi.advanceTimersByTimeAsync(500);
    expect(queue.isRefreshing.value).toBe(true);

    resolveSecond("second");
    await second;
    expect(queue.installedModels.value).toEqual(["second"]);
    await vi.advanceTimersByTimeAsync(500);
    expect(queue.isRefreshing.value).toBe(false);
  });
});
