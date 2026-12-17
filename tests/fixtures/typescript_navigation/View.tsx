import { format } from "./engine.js"; // module: tsx-import

declare global {
  namespace JSX {
    interface IntrinsicElements { section: {}; }
  }
}

export function View() {
  return <section>{format(" card ")}</section>; // call: jsx-expression
}
