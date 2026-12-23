// Keep the original imports, default state and advertised names for existing clients.
import { createStore } from "./data.mjs";
import { createTools } from "./tools.mjs";
export { validateArgs } from "./validation.mjs";
export function createWaTools(waStore) {
  return createTools(createStore({ waStore }), { legacy: true });
}
