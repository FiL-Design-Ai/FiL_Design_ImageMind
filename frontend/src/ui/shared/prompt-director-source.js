import { graphLink, inputConnected, inputLinkId } from "@/nodes2/graphAccess";
const textSources = new Set(["PrimitiveString", "PrimitiveStringMultiline"]);

function uniqueSubgraphPath(root, target) {
  const paths = [];
  function visit(graph, path, ancestors) {
    if (paths.length > 1 || ancestors.has(graph)) return;
    if (graph === target) {
      paths.push(path);
      return;
    }
    const next = new Set(ancestors).add(graph);
    for (const host of graph._nodes ?? []) {
      if (host.subgraph) visit(host.subgraph, [...path, host], next);
    }
  }
  visit(root, [], new Set());
  return paths.length === 1 ? paths[0] : null;
}

export function trackPromptSourceNavigation(canvas) {
  let trail = [];
  let opening;

  function pathTo(graph) {
    const root = graph.rootGraph ?? graph;
    if (graph === root) return [];
    let owner = root;
    for (const [index, host] of trail.entries()) {
      if (owner.getNodeById(host.id) !== host) break;
      owner = host.subgraph;
      if (owner === graph) return trail.slice(0, index + 1);
    }
    return uniqueSubgraphPath(root, graph);
  }

  canvas.canvas.addEventListener("subgraph-opening", ({ detail }) => {
    opening = { detail, path: pathTo(detail.closingGraph) };
  });
  canvas.canvas.addEventListener("litegraph:set-graph", ({ detail }) => {
    const index = trail.findIndex(host => host.subgraph === detail.newGraph);
    trail = index < 0 ? [] : trail.slice(0, index + 1);
  });
  canvas.canvas.addEventListener("subgraph-opened", ({ detail }) => {
    const path = opening?.detail === detail ? opening.path : pathTo(detail.closingGraph);
    opening = undefined;
    trail = path ? [...path, detail.fromNode] : [];
  });

  return node => {
    const graph = node.graph;
    if (!graph || graph !== canvas.graph) return null;
    const path = pathTo(graph);
    if (!path) return null;
    let receiver = node;
    let slot = "source_prompt";
    for (const host of path.toReversed()) {
      const link = graphLink(receiver.graph, inputLinkId(receiver, slot));
      if (!link?.originIsIoNode) break;
      slot = link.origin_slot;
      if (!inputConnected(host, slot) && !host.inputs?.[slot]?.widgetId) return { unbound: true };
      receiver = host;
    }
    return {
      root: graph.rootGraph ?? graph,
      executionId: [...path.map(host => host.id), node.id].join(":"),
    };
  };
}

export function resolvePromptSource(output, nodeId) {
  const source = output?.[nodeId]?.inputs?.source_prompt;
  if (typeof source === "string") return { text: source };
  if (!Array.isArray(source)) return {};
  const [originId, slot] = source;
  const origin = output[originId];
  if (!origin) return {};
  const value = origin.inputs?.value;
  if (slot === 0 && textSources.has(origin.class_type) && typeof value === "string") {
    return { text: value };
  }
  return { link: source };
}

export async function evaluatePromptSource(api, output, link, signal) {
  // PreviewAny returns the exact string in its UI output. Targeting it only
  // runs the dependencies of this wire and leaves the saved graph intact.
  const target = `fil-source-preview-${crypto.randomUUID()}`;
  const prompt = { [target]: { class_type: "PreviewAny", inputs: { source: link } } };
  const pending = [link[0]];
  while (pending.length) {
    const id = pending.pop();
    if (Object.hasOwn(prompt, id) || !Object.hasOwn(output, id)) continue;
    const upstream = output[id];
    prompt[id] = upstream;
    for (const input of Object.values(upstream.inputs)) {
      if (Array.isArray(input) && input.length === 2 && Number.isInteger(input[1])) pending.push(input[0]);
    }
  }
  const queue = await api.fetchApi("/prompt", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Comfy-Usage-Source": "comfyui-frontend" },
    body: JSON.stringify({ prompt, partial_execution_targets: [target], client_id: api.clientId }),
    signal,
  });
  if (!queue.ok) throw new Error("ComfyUI could not queue this source. Check the upstream inputs and try again.");
  const { prompt_id: job } = await queue.json();
  if (!job) throw new Error("ComfyUI did not return a job for this source.");

  const deadline = AbortSignal.any([signal, AbortSignal.timeout(180_000)]);
  while (!deadline.aborted) {
    const response = await api.fetchApi(`/history/${encodeURIComponent(job)}`, { signal: deadline });
    if (!response.ok) throw new Error("ComfyUI could not retrieve the source result.");
    const entry = (await response.json())[job];
    if (entry) {
      const text = entry.outputs?.[target]?.text?.[0];
      if (typeof text === "string") return text;
      throw new Error("This run did not return any text. Check the source in the ComfyUI queue.");
    }
    await new Promise(resolve => setTimeout(resolve, 750));
  }
  deadline.throwIfAborted();
}
