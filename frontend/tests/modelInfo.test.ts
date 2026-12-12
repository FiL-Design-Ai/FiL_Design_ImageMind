import { ref } from "vue";
import { expect, it, vi } from "vitest";
import { getJson } from "@/api/client";
import { useModelInfo } from "@/components/nodes/modelCycler/useModelInfo";

vi.mock("@/api/client", () => ({ getJson: vi.fn() }));

it("ignores a slower reply after the same model has been reopened", async () => {
  let finishFirst!: (value: { model_title: string }) => void;
  vi.mocked(getJson)
    .mockImplementationOnce(() => new Promise((resolve) => { finishFirst = resolve; }))
    .mockResolvedValueOnce({ model_title: "Current" });
  const info = useModelInfo(ref("Checkpoints"));
  const first = info.show("model.safetensors", 0);
  info.open.value = false;
  await info.show("model.safetensors", 0);
  finishFirst({ model_title: "Stale" });
  await first;
  expect(info.detail.value?.model_title).toBe("Current");
});
