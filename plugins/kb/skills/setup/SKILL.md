---
name: setup
description: Use when asked to prepare the local Knowledge Base runtimes and initialize a source map for approved Git paths.
disable-model-invocation: true
---

# Set up and initialize the local source map

This preview checks Windows x64, trusted Git for Windows, and 64-bit Python 3.14. It only prepares tools needed for the approved scope. It does not build, run, or publish the project.

The user chooses the project and the folders, and approves or declines a plan. Setup finds framework versions, project links, package versions, and compile files itself. Never ask the user to find a DLL, a version, a package list, or a cache path.

1. Confirm the Git root and specific repository-relative paths to scan. Use the user's existing explicit scope if provided. Do not default to scanning all files or add files to Git.
2. Resolve `run.py` relative to **this installed SKILL.md**. Use a trusted Python outside the project, with isolated startup. Pass paths as quoted arguments rather than generated shell code.

   ```text
   python -I -S "<installed setup skill directory>/run.py" --repo "<Git root>" --allow "<approved path>"
   ```

   Repeat `--allow` or `--exclude` for more paths. To let the C# compiler see supporting project files without adding them to the map or Knowledge Base, pass `--support-allow "<approved support path>"` only after the user explicitly approves those paths. If the user requests an already staged Vue preview, confirm its major and add `--vue-major 2` or `--vue-major 3`. Setup does not download Vue previews.

3. If the runner exits with code 3 and `status: approval_required`, show the proposed C# projects, target frameworks, and any `csharp_context.warnings`. List the **name, version, download size, and source** of any packages. For C# also show:

   - `csharp_context.downloads`: missing package references that setup can fetch after approval. List ID, version, size, `origin`, `source`, the projects that use each one, and `destination`. Only the listed `assets` are used, and only for compile-time analysis.
   - `csharp_context.unresolved`: references that setup cannot supply, with the reason. The map stays partial for the projects named there.
   - `csharp_context.support_proposals`: tracked C# project folders that are outside `--allow` (for example, shared base types or referenced projects needed for accurate C# call resolution). Explain in plain product terms that approving `--support-allow "<path>"` lets the compiler understand types and extensions from those folders without adding their files, symbols, or text to the source map or Knowledge Base. Never add `--support-allow` silently.
   - `csharp_context.omitted_metadata`: project imports or referenced `.csproj` files missing from tracked metadata, which keep the compilation partial.
   - `csharp_context.compilation_support`: when `--support-allow` is supplied, show the approved support paths, file count, owning projects, and content digest. Any edit to a support file invalidates the approval ID.

   Ask whether to continue with exactly that plan. If the user declines the whole plan, stop. If the user approves proposed compilation-support folders, rerun with explicit `--support-allow "<path>"` and show the new plan for approval. If the user declines only the reference downloads, rerun with `--no-reference-downloads` and show the new plan. If the map already exists, ask before you add `--replace-map`. Do not write a manifest or choose loose mode for the user without approval.
4. After explicit approval, rerun the **same command and scope**, adding `--approve "<approval_id>"` with the fresh ID from that plan. Never supply an ID preemptively. If the plan changes, show the new list and ask again. The runner verifies approved packages, rechecks runtime readiness, and initializes the map automatically.
5. A complete supported context may run without a second question. A newly installed runtime or reference may reveal a context decision; if the runner returns another approval plan, show it and wait. Report `docs/kb/source-map.json` only after success. If setup says that the Roslyn helper does not support project context, report that a plugin version with a compatible helper is needed. Do not switch to `--csharp-loose` to get past it. Report unavailable catalog/packages or other errors as blockers; do not substitute a project runtime, bypass host permissions, or send the map or raw source externally. If a draft cannot be produced, interpret the reported limitation using existing configuration. If a choice is required, ask about the specific target or scope. Do not run a build, restore packages, or substitute a random dependency to make the scan proceed. References that the user's own earlier restore left in the local NuGet cache are reused automatically.
