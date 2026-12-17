export interface Formatter { write(text: string): string; }
export type Payload = { value: string };
export enum Mode { Read = 1, Write = 2 }

export function normalize<T extends string>(text: T): string {
  return text.trim();
}

export const format = (text: string): string => normalize(text); // call: arrow

export default function render(text: string): string {
  return format(text); // call: default-local
}

export class DefaultFormatter implements Formatter {
  readonly prefix = ">";
  write(text: string): string {
    return this.prefix + normalize(text); // call: class-local
  }
}
