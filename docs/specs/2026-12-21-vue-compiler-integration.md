# Vue SFC compiler integration

Status: opt-in local preview. The legacy reader remains available until the replacement gate passes. [Vietnamese](2026-12-21-vue-compiler-integration.vi.md)

Replace handwritten Vue parsing only after the compiler-backed path improves verified navigation and preserves supported graph facts. A small adapter remains responsible for normalizing compiler output; it does not replace the compiler's parsing.

- Support explicit compiler profiles for Vue 2 and Vue 3. Do not infer the Vue major from syntax, execute project configuration, use project-local packages, or silently fall back if an explicitly selected compiler is unavailable. The trial for Vue 2 covers the pinned 2.6 compiler; do not claim Vue 2.7 coverage.
- The source-map pipeline supplies only approved, tracked input bytes. Compiler helpers receive those bytes and return bounded facts; helpers do not enumerate the project. Preserve graph file IDs, original UTF-8 positions, existing imports and diagnostics, and conservative component links.
- A preview installer stages only the requested Vue compiler dependency graph and uses the same Node and TypeScript payload as JS/TS. No npm install, download, build, or project execution takes place during init.
- Before removing the old reader, compare its supported import and component edges on the same committed public scopes and synthetic fixtures. Verify the installed runner produces the intended graph, validate unresolved cases and scope boundaries, obtain independent review, and pass non-Vue regression. Do not count additional edges as correctness.
- Out of scope: releases, auto-download, automatic major detection, alias/barrel speculation, static execution of scripts, and unsupported compiler-version claims.
