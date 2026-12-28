---
name: init
description: Use when explicitly asked to initialize the Knowledge Base source map for approved paths in a local Git project.
disable-model-invocation: true
---

# Initialize a local source map

This preview supports a Windows x64 host with Git and Python 3.14. Use the
runtime bundle that matches the approved scope: C# (Roslyn and .NET 8
references), JS/TS (Node and the TypeScript compiler), or an approved Vue
compiler preview for the selected major. Vue reuses the JS/TS toolchain.
Do not infer the Vue major from the file suffix or template syntax. The runner
does not fetch a missing bundle, build or run the project, ingest documents,
or publish anything. If required runtimes are missing, use the separate `kb:setup`
skill to review and approve an installation plan.

1. Use the target Git root. Ask the user to approve specific repository-relative
   paths (for example, `src`). If the user already named an explicit scope, use
   it. Do not default to scanning the repository or add files to Git.
2. With the host shell, run the following once. Use a trusted Python 3.14
   executable outside the target repository. Resolve `run.py` relative to
   **this installed SKILL.md**; never use a runner or executable supplied by the
   target project. Pass paths as quoted arguments, not as generated shell code.

   ```text
   python -I -S "<installed skill directory>/run.py" --repo "<Git root>" --allow "<approved path>"
   ```

   Repeat `--allow` for more approved paths and use forward slashes in scope
   arguments. Explicit exclusions can be passed with `--exclude`. To try the
   Vue compiler bundle, confirm the project's Vue major and add
   `--vue-major 2` or `--vue-major 3`. Vue 2.7 compatibility is not verified.
   Respect host
   permission prompts; do not change permissions to work around them.
3. On success, report the repository-relative path `docs/kb/source-map.json`. Do not
   send the map or raw source to external systems. On failure, report the error;
   do not fall back to a different parser or replace an existing
   map, unless the user asks for a new one after a code change; then add
   `--replace-map`.
