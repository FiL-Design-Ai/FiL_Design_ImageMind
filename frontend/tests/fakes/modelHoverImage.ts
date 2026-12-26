import { vi } from "vitest";

/** jsdom does not load image resources. Model a successful local thumbnail. */
export function mockModelHoverImage() {
  return vi.spyOn(window, "Image").mockImplementation(function () {
    const image = document.createElement("img");
    Object.defineProperties(image, {
      naturalWidth: { value: 160 },
      naturalHeight: { value: 200 },
    });
    queueMicrotask(() => image.dispatchEvent(new Event("load")));
    return image;
  });
}
