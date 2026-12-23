export interface Preferences {
  view: "compact" | "list" | "cards";
  thumb: number; zoom: "hover" | "click" | "off"; zoomSize:number;
  names: "short" | "path" | "suffix"; inactive: "collapse" | "dim" | "hide";
  numbers:boolean; limit:number; split:boolean; strength:number; clip:number;
  min:number; max:number; step:number; fine:number; exact:boolean; reset:boolean; wheel:boolean;
}
export const DEFAULTS: Readonly<Preferences>;
