import service, { ping as exact } from "./service.js";
import * as api from "./service.js";
import { bridge } from "./relay.mjs";
import { collide } from "./duplicate";
import { unsafe } from "./trap.js";

export function run() {
    exact();
    service();
    api.ping();
    bridge();
    collide();
    unsafe();
}

export function shadow(exact) {
    exact();
}
