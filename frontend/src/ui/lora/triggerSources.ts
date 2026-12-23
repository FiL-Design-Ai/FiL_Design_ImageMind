import { shallowReactive, type ComputedRef } from "vue";

export interface TriggerSource {
  name: string;
  words: string;
}

// Share the loader's existing metadata with connected panels only. Nothing
// from this cache is serialized into the workflow or sent to the backend.
export const triggerSources = shallowReactive(
  new WeakMap<object, ComputedRef<TriggerSource[]>>()
);
