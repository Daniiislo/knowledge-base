export function run(): string { return "outer"; }
export function stable(): string { return "old callable"; }

export function nested(): string {
  function run(): string { return "nested"; } // declaration: nested
  return run(); // resolves: nested
}

export function temporal(flag: boolean): string {
  if (flag) {
    run(); // unresolved: temporal
    const run = () => "later";
    return run();
  }
  return "none";
}

export function destructure(record: { run: () => string }): string {
  const { run } = record;
  return run(); // unresolved: destructured
}

export function catches(): void {
  try {
    throw { run: stable };
  } catch ({ run }) {
    run(); // unresolved: catch
  }
}

export function reassignment(): string {
  let selected = stable;
  selected = () => "new callable";
  return selected(); // unresolved: reassigned
}

export function defaultScope(value = stable()): string { // resolves: default-initializer
  function stable(): string { return "body-only"; }
  return value + stable();
}
