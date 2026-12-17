const choose = <T,>(value: T): T => value;

export function Panel(props: { label: string }) {
  return <>{props.label}</>;
}

export function Screen() {
  return <Panel label={choose("Details")} />;
}
