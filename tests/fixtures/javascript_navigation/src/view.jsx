import { ping } from "./service.js";
export const View = () => <button onClick={() => ping()}>Go</button>;
