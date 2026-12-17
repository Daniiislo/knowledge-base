export namespace Billing {
  export function quote(value: number): number { return value; }
}
export abstract class Base {
  abstract execute(): string;
}
export class Concrete extends Base {
  constructor(private readonly label: string) { super(); }
  override execute(): string { return this.label; }
  static create(label: string): Concrete { return new Concrete(label); }
}
export const { ratio, name: display } = { ratio: 1, name: "delta" };
export const [first, second] = [1, 2];
