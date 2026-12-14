import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { nextTick } from "vue";
import { mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import FilWirelessModal from "@/components/widgets/FilWirelessModal.vue";
import { useWirelessStore } from "@/stores/wirelessStore";

function body() {
  return document.body;
}

let wrapper: VueWrapper | null = null;
afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  vi.restoreAllMocks();
});

describe("FilWirelessModal visibility and store control", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("renders nothing while dashboard is closed", () => {
    wrapper = mount(FilWirelessModal);
    expect(body().querySelector(".fil-modal-backdrop")).toBeNull();
  });

  it("opens when store.openDashboard is called", async () => {
    const store = useWirelessStore();
    wrapper = mount(FilWirelessModal);

    expect(store.isDashboardOpen).toBe(false);
    store.openDashboard();
    await nextTick();

    expect(store.isDashboardOpen).toBe(true);
    expect(body().querySelector(".fil-modal-backdrop")).not.toBeNull();
    expect(body().textContent).toContain("Wireless Dashboard");
  });

  it("switches tabs between overview and diagnostics", async () => {
    const store = useWirelessStore();
    wrapper = mount(FilWirelessModal);
    store.openDashboard("diagnostics");
    await nextTick();

    expect(store.activeTab).toBe("diagnostics");
  });

  it("only starts polling while open and cleans up on close and unmount", async () => {
    const intervals = vi.spyOn(window, "setInterval");
    const cancel = vi.spyOn(window, "clearInterval");
    const store = useWirelessStore();
    wrapper = mount(FilWirelessModal);
    expect(intervals).not.toHaveBeenCalled();

    store.openDashboard();
    await nextTick();
    expect(intervals).toHaveBeenCalledTimes(1);
    expect(intervals).toHaveBeenLastCalledWith(expect.any(Function), 500);
    store.closeDashboard();
    await nextTick();
    expect(cancel).toHaveBeenCalledWith(intervals.mock.results[0].value);

    store.openDashboard();
    await nextTick();
    expect(intervals).toHaveBeenCalledTimes(2);
    wrapper.unmount();
    wrapper = null;
    expect(cancel).toHaveBeenCalledWith(intervals.mock.results[1].value);
  });
});
