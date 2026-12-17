function audited(_: unknown, __: unknown) {}

export type ElementOf<T> = T extends readonly (infer U)[] ? U : never;
export type KeyOf<T extends string> = `key:${T}`;

@audited
export class Account {
  #balance = 0;
  get total() { return this.#balance; }
  add(value: number) { this.#balance += value; }
}

export const settings = { retries: 2 } satisfies { retries: number };
export const fallback = (amount?: number) => amount ?? settings.retries;

export function notify(target: { send?: (text: string) => void }): void {
  target.send?.("hello"); // observed: optional
}
