import { present as show, flag } from "./facade.js"; // module: barrel
import render, * as engine from "./engine.js"; // module: named-default
import type { Formatter } from "./engine.js"; // module: type-only
import "./bridge.mjs"; // module: esm-side-effect

export function run(): string {
  return show("one") // call: imported-alias
    + flag() // call: imported-star
    + render("two") // call: imported-default
    + engine.normalize("three"); // call: namespace
}

export function shadow(show: (text: string) => string): string {
  return show("four"); // unresolved: parameter
}

export function unknown(formatter: Formatter): string {
  return formatter.write("five"); // unresolved: receiver
}

export function format(text: string): string {
  return text;
}

export function blockScope(): string {
  const format = (text: string): string => text + "!"; // declaration: shadowed binding
  return format("six"); // call: lexical-shadow
}

export function dynamicKey(key: "format", service: Record<string, () => string>): string {
  return service[key](); // unresolved: computed
}
