type NodeId = number | string;
type Position = [number, number];

interface TemplateNode {
  id: NodeId;
  pos: Position;
  size?: Position;
  inputs?: Array<{ link?: number | null }>;
  outputs?: Array<{ links?: number[] | null }>;
}

type LegacyLink = [number, NodeId, number, NodeId, number, string | number];
interface Link {
  id: number;
  origin_id: NodeId;
  origin_slot: number;
  target_id: NodeId;
  target_slot: number;
  type: string | number;
}

interface Group {
  id?: number;
  bounding: [number, number, number, number];
}

export interface SerializedWorkflow {
  version?: number;
  nodes: TemplateNode[];
  links?: Array<LegacyLink | Link> | null;
  groups?: Group[];
  last_node_id?: number;
  last_link_id?: number;
  state?: { lastNodeId?: number; lastLinkId?: number; lastGroupId?: number };
}

function normalizeLink(link: LegacyLink | Link): Link {
  if (!Array.isArray(link)) return link;
  const [id, origin_id, origin_slot, target_id, target_slot, type] = link;
  return { id, origin_id, origin_slot, target_id, target_slot, type };
}

/** Place a bundled gallery template beside the current graph with fresh node and wire IDs. */
export function appendWorkflow(current: SerializedWorkflow, template: SerializedWorkflow): SerializedWorkflow {
  if (!Array.isArray(current?.nodes) || !Array.isArray(template?.nodes)) {
    throw new Error("Cannot append a workflow without a node list.");
  }
  const currentLinks = current.links ?? [];
  let nodeId = current.nodes.reduce(
    (max, node) => Math.max(max, Number(node.id) || 0),
    Math.max(current.last_node_id ?? 0, current.state?.lastNodeId ?? 0),
  );
  let linkId = currentLinks.reduce(
    (max, link) => Math.max(max, normalizeLink(link).id),
    Math.max(current.last_link_id ?? 0, current.state?.lastLinkId ?? 0),
  );
  let groupId = (current.groups ?? []).reduce(
    (max, group) => Math.max(max, group.id ?? 0),
    current.state?.lastGroupId ?? 0,
  );
  const nodeIds = new Map(template.nodes.map(node => [node.id, ++nodeId]));
  const linkIds = new Map<number, number>();
  const modern = (current.version ?? 0.4) >= 1;
  const links = (template.links ?? []).map(normalizeLink).map((link): LegacyLink | Link => {
    const origin_id = nodeIds.get(link.origin_id);
    const target_id = nodeIds.get(link.target_id);
    if (origin_id === undefined || target_id === undefined) {
      throw new Error("Cannot append a template with a link to a missing node.");
    }
    const id = ++linkId;
    linkIds.set(link.id, id);
    return modern
      ? { ...link, id, origin_id, target_id }
      : [id, origin_id, link.origin_slot, target_id, link.target_slot, link.type];
  });
  const right = current.nodes.reduce((max, node) => Math.max(max, node.pos[0] + (node.size?.[0] ?? 300)), 0);
  const left = template.nodes.reduce((min, node) => Math.min(min, node.pos[0]), 0);
  const offset = current.nodes.length ? right + 120 - left : 0;
  const nodes = template.nodes.map((node): TemplateNode => ({
    ...node,
    id: nodeIds.get(node.id)!,
    pos: [node.pos[0] + offset, node.pos[1]],
    inputs: node.inputs?.map(input => ({
      ...input,
      link: input.link == null ? input.link : linkIds.get(input.link) ?? null,
    })),
    outputs: node.outputs?.map(output => ({
      ...output,
      links: output.links?.flatMap(id => linkIds.has(id) ? [linkIds.get(id)!] : []) ?? output.links,
    })),
  }));
  const groups = (template.groups ?? []).map((group): Group => {
    const [x, y, width, height] = group.bounding;
    return { ...group, id: ++groupId, bounding: [x + offset, y, width, height] };
  });
  return {
    ...current,
    nodes: [...current.nodes, ...nodes],
    links: [...currentLinks, ...links],
    groups: [...(current.groups ?? []), ...groups],
    ...(modern
      ? { state: { ...current.state, lastNodeId: nodeId, lastLinkId: linkId, lastGroupId: groupId } }
      : { last_node_id: nodeId, last_link_id: linkId }),
  };
}
