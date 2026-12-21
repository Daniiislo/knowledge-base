---
name: setup
description: Use when asked to prepare the local Knowledge Base runtimes and initialize a source map for approved Git paths.
disable-model-invocation: true
---

# Set up and initialize the local source map

This preview checks Windows x64, trusted Git for Windows, and 64-bit Python 3.14. It only prepares tools needed for the approved scope. It does not build, run, or publish the project.

1. Confirm the Git root and specific repository-relative paths to scan. Use the user's existing explicit scope if provided. Do not default to scanning all files or add files to Git.
2. Resolve `run.py` relative to **this installed SKILL.md**. Use a trusted Python outside the project, with isolated startup. Pass paths as quoted arguments rather than generated shell code.

   ```text
   python -I -S "<installed setup skill directory>/run.py" --repo "<Git root>" --allow "<approved path>"
   ```

   Repeat `--allow` or `--exclude` for more paths. If the user requests an already staged Vue preview, confirm its major and add `--vue-major 2` or `--vue-major 3`. Setup does not download Vue previews.

3. If the runner exits with code 3 and `status: approval_required`, show the proposed C# projects, target frameworks, and any `csharp_context.warnings`. List the **name, version, download size, and source** of any packages. Ask whether to continue with exactly that plan. If the user declines, stop. Do not write a manifest or choose loose mode for the user without approval.
4. After explicit approval, rerun the **same command and scope**, adding `--approve "<approval_id>"` with the fresh ID from that plan. Never supply an ID preemptively. If the plan changes, show the new list and ask again. The runner verifies approved packages, rechecks runtime readiness, and initializes the map automatically.
5. A complete supported context may run without a second question. A newly installed runtime may reveal a context decision; if the runner returns another approval plan, show it and wait. Report `kb-source-map.json` only after success. Report unavailable catalog/packages or other errors as blockers; do not substitute a project runtime, bypass host permissions, or send the map or raw source externally. If a draft cannot be produced, interpret the reported limitation using existing configuration. If a choice is required, ask about the specific target or scope. Do not run a build, restore packages, or substitute a random dependency to make the scan proceed.
