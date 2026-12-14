// The graph's setting can opt a widget out while it is already mounted.
export function widgetMotionPreference(element, followPackSetting = false) {
  const { documentElement: root, defaultView: view } = element.ownerDocument;
  const system = view.matchMedia("(prefers-reduced-motion: reduce)");

  return {
    get disabled() {
      return system.matches || (followPackSetting && root.dataset.filMotion === "off");
    },
    subscribe(update) {
      system.addEventListener("change", update);
      const observer = followPackSetting ? new view.MutationObserver(update) : null;
      observer?.observe(root, { attributes: true, attributeFilter: ["data-fil-motion"] });
      return () => {
        system.removeEventListener("change", update);
        observer?.disconnect();
      };
    },
  };
}
