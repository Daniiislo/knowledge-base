import { ready } from "./wire.cjs"; // module: cjs
import type { ready as typeOnly } from "./wire.cjs"; // module: erased
import { collision } from "./fanout.js"; // module: conflict
import { chosen } from "./choice.js"; // module: extension
import { expectExternal } from "@example/external";

export function checks(): boolean {
  expectExternal(); // unresolved: external-package
  typeOnly(); // unresolved: type-only
  collision(); // unresolved: star-ambiguity
  return ready() && chosen(); // resolves: cjs-and-extension
}
