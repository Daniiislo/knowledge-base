# Create the source map

```text
kb map --repo "<Git root>" --allow "<approved folder>"
```

Repeat `--allow` and `--exclude`; both take paths relative to the project. Use the code folders that the user approved. The command finds projects, frameworks, packages and compile files itself, so never ask the user for a library, a version or a cache path.

| Result | What to do |
| --- | --- |
| Success | The map is in `docs/kb/source-map.json`. Go on. |
| Exit code 3, `approval_required` | Nothing was downloaded or changed. Show the plan, as below, and ask. |
| A map already exists | Add `--replace-map` when the code changed or the user wants a new one. Otherwise keep it. |
| Error | Report it. Do not try another tool, a guessed version or a looser mode. |

## Show a plan

List the name, version, size and source of each download, then what the plan leaves incomplete:

- `csharp_context.downloads`: compile-time packages that are missing. Their assets are only read, never run.
- `csharp_context.unresolved` and `omitted_metadata`: references that cannot be supplied, with the reason. The map stays partial for these projects.
- `csharp_context.support_proposals`: project folders outside the scope that the compiler needs to understand shared types. Approving one lets the compiler read it, but adds none of its files to the map or the KB.
- `csharp_context.warnings`.

| The user | Next command |
| --- | --- |
| Agrees | The same command with `--approve "<approval_id>"` from this plan |
| Agrees to a support folder | Add `--support-allow "<path>"`; show the new plan |
| Refuses the packages only | Add `--no-reference-downloads`; show the new plan |
| Refuses everything | Go on without a map, or stop, as the user prefers |

An approval covers exactly the plan that was shown. When the command returns another plan, show that one too.

For Vue files, confirm the major version with the user and add `--vue-major 2` or `3`; the suffix does not show it. If the plugin has no compiler for Vue, leave the option out and tell the user that the map lacks the `.vue` files.
