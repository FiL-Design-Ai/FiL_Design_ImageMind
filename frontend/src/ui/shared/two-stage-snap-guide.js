const guidesByCanvas = new WeakMap();

export function attachTwoStageSnapGuide(canvas, node, host) {
  if (!canvas || typeof canvas.drawSnapGuide !== "function") return () => {};
  let guides = guidesByCanvas.get(canvas);
  if (!guides) {
    guides = new WeakMap();
    guidesByCanvas.set(canvas, guides);
    const drawSnapGuide = canvas.drawSnapGuide;
    canvas.drawSnapGuide = function (ctx, item, ...options) {
      const frame = globalThis.LiteGraph?.vueNodesMode && !item?.flags?.collapsed
        ? guides.get(item)?.closest(".lg-node")
        : null;
      const height = frame?.offsetHeight;
      if (height > 0) {
        const [x, y, width] = item.boundingRect;
        // The stage panel sizes its DOM independently of the serialized
        // LiteGraph size. Snap the visible frame without resizing the node.
        return drawSnapGuide.call(this, ctx, {
          pos: item.pos,
          boundingRect: [x, y, width, height],
        }, ...options);
      }
      return drawSnapGuide.call(this, ctx, item, ...options);
    };
  }
  guides.set(node, host);
  return () => { if (guides.get(node) === host) guides.delete(node); };
}
