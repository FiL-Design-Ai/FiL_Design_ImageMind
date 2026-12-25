import { expect, type Locator, type Page } from "@playwright/test";

/**
 * What a running ComfyUI puts on `window`, and the two things every smoke test
 * does with it.
 *
 * One declaration, shared. TypeScript merges `declare global` across files by
 * *intersecting* nothing and demanding the shapes match exactly, so a second
 * spec describing `window.app` even slightly differently fails the build
 * (TS2717) — which is how this file came to exist. The same reason the frontend
 * suite has one `tests/fakes/comfyHost.ts` instead of a stand-in per test file:
 * a host described twice is described wrong at least once.
 *
 * Only the members the suite actually drives are listed. This is not a model of
 * ComfyUI's API, it is the surface we depend on — keep it that way.
 */
declare global {
  interface Window {
    app: {
      graph: { _nodes: unknown[]; add(node: unknown): void; serialize?(): unknown };
      canvas?: {
        canvas?: HTMLCanvasElement;
        ds?: { scale: number; offset?: [number, number] };
        centerOnNode?(node: unknown): void;
        setDirty?(a: boolean, b: boolean): void;
        getNodeMenuOptions?(node: unknown): unknown[];
      };
      loadGraphData?(data: unknown): Promise<void>;
      extensionManager: {
        command: { execute(id: string): Promise<void> };
        workflow: {
          activeWorkflow?: { path?: string };
          openWorkflows?: Array<{ path?: string }>;
          closeWorkflow(workflow: unknown, options?: { warnIfUnsaved?: boolean }): Promise<void>;
        };
      };
    };
    LiteGraph: {
      /** Filled from the backend's `object_info`; always present once the app boots. */
      registered_node_types: Record<string, unknown>;
      createNode(type: string): unknown;
    };
  }
}

/**
 * A blank scratch workflow to work in.
 *
 * Never the one the user has open: adding a node to a draft workflow overwrites
 * it in localStorage and `graph.remove()` does not bring it back, which is a
 * lesson this project paid for once already.
 */
export async function openBlankWorkflow(page: Page): Promise<void> {
  await page.waitForFunction(() => Boolean(window.app?.graph), null, { timeout: 150_000 });
  // Host version notices can cover the controls near the edge of the canvas.
  // Keep the notices visible in screenshots without letting them intercept clicks.
  await page.evaluate(() => {
    if (document.getElementById("fil-smoke-toast-style")) return;
    const style = document.createElement("style");
    style.id = "fil-smoke-toast-style";
    style.textContent = '[data-testid="toast"][data-toast-kind="warning"], [data-testid="toast"][data-toast-kind="warning"] * { pointer-events: none !important; }';
    document.head.append(style);
  });
  // Release notes arrive asynchronously and can cover an output socket. The
  // raw mouse drag used by smoke tests has no Playwright actionability check.
  const releaseNotes = page.locator(".whats-new-popup-container .whats-new-popup");
  await page.addLocatorHandler(releaseNotes, async (popup) => {
    await popup.getByRole("button", { name: "Close", exact: true }).click();
  });
  const templates = page.getByRole("dialog").filter({ has: page.getByTestId("template-workflows-content") });
  await page.addLocatorHandler(templates, async () => {
    await templates.getByRole("button", { name: "Close dialog" }).click();
  });
  await page.evaluate(async () => {
    await window.app.extensionManager.command.execute("Comfy.NewBlankWorkflow");
  });
  await expect.poll(() => page.evaluate(() => window.app.graph._nodes.length)).toBe(0);
}

/** Use the Jelly exact-value editor when the original number field is hidden. */
export async function fillNumber(input: Locator, value: string): Promise<void> {
  const field = input.locator(
    'xpath=ancestor::*[@data-fil-ui-preview-jelly or contains(concat(" ", normalize-space(@class), " "), " fil-provider-jelly-row ")][1]',
  );
  const range = field.getByRole("slider");
  if (await range.isVisible()) await range.press("Enter");
  await input.fill(value);
  await input.press("Enter");
}

export async function nodePanel(page: Page, id: number, panel: string): Promise<Locator> {
  await expect.poll(() => page.evaluate(({ id, panel }) => {
    const node = window.app.graph._nodes.find((item) => String((item as { id: number }).id) === String(id));
    const widgets = (node as { widgets?: Array<{ element?: HTMLElement }> })?.widgets ?? [];
    for (const widget of widgets) {
      const element = widget.element?.querySelector<HTMLElement>(panel);
      if (element?.isConnected) {
        element.dataset.filSmokeNode = String(id);
        return true;
      }
    }
    return false;
  }, { id, panel })).toBe(true);
  return page.locator(`${panel}[data-fil-smoke-node="${id}"]`);
}

/** Close the scratch workflow again, unsaved changes and all. */
export async function closeScratchWorkflow(page: Page): Promise<void> {
  await page.evaluate(async () => {
    const workflows = window.app.extensionManager.workflow;
    if (workflows.activeWorkflow) {
      await workflows.closeWorkflow(workflows.activeWorkflow, { warnIfUnsaved: false });
    }
  });
}

export async function expectInputTextToFit(input: Locator): Promise<void> {
  await expect(input).toBeVisible();
  await expect.poll(() => input.evaluate(async (element: HTMLInputElement) => {
    await document.fonts.ready;
    const style = getComputedStyle(element);
    const context = document.createElement("canvas").getContext("2d");
    if (!context) throw new Error("Cannot measure the input text");
    context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const width = context.measureText(element.value).width;
    const spacing = (parseFloat(style.letterSpacing) || 0) * element.value.length;
    return width + spacing + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight) - element.clientWidth;
  }), { message: "Input text should fit without horizontal clipping" }).toBeLessThanOrEqual(1);
}

export async function expectRestoredWidgetLinks(
  page: Page,
  kind: string,
  values: Record<string, string | number | boolean>,
  localValues: Record<string, string | number | boolean> = {},
): Promise<void> {
  const inputs = await page.evaluate(async ({ kind, values, localValues }) => {
    type WidgetNode = {
      id: string | number;
      pos: [number, number];
      inputs: Array<{ name: string; link: string | number | null }>;
      widgets: Array<{ name: string; value: unknown }>;
      connect(slot: number, target: WidgetNode, input: number): unknown;
    };
    const make = (type: string, pos: [number, number]) => {
      const node = window.LiteGraph.createNode(type) as WidgetNode | null;
      if (!node) throw new Error(`Node unavailable: ${type}`);
      node.pos = pos;
      window.app.graph.add(node);
      return node;
    };
    const target = make(kind, [120, 80]);
    for (const widget of target.widgets) {
      if (Object.hasOwn(localValues, widget.name)) widget.value = localValues[widget.name];
    }
    for (const [index, [name, value]] of Object.entries(values).entries()) {
      const source = make("PrimitiveNode", [-280, 60 + index * 80]);
      const slot = target.inputs.findIndex(input => input.name === name);
      if (slot < 0) throw new Error(`Missing socket ${name}`);
      source.connect(0, target, slot);
      if (target.inputs[slot].link == null) throw new Error(`Connection refused: ${name}`);
      source.widgets[0].value = value;
    }
    await window.app.loadGraphData?.(JSON.parse(JSON.stringify(window.app.graph.serialize?.())));
    const app = window.app as unknown as {
      graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
    };
    return (await app.graphToPrompt()).output[String(target.id)].inputs;
  }, { kind, values, localValues });
  expect(inputs).toMatchObject(values);
  expect(inputs).not.toHaveProperty("control_after_generate");
}
