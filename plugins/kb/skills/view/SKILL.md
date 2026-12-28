---
name: view
description: Use when explicitly asked to draw a source map, or a joined map of several repositories, as one local page.
disable-model-invocation: true
---

# Draw a source map

The page shows every mapped function and call, and opens the source at the line of a call. It needs no server and no network.

The page contains source text. Write it to a private folder outside every repository, and do not publish or send it.

## Create the page

Use a trusted Python 3.11 or later outside the project. Resolve `run.py` relative to **this installed SKILL.md**, quote every path and make every path absolute.

1. For one repository:

   ```text
   python -I -S "<installed skill directory>/run.py" --graph "<Git root>/docs/kb/source-map.json" --repo "<Git root>" --output "<private folder>/map.html"
   ```

2. For a joined map, name the folder of each repository as in the connection file. A repository that you leave out is drawn without its code:

   ```text
   python -I -S "<installed skill directory>/run.py" --graph "<private folder>/joined.json" --repo "web=<folder>" --repo "orders=<folder>" --output "<private folder>/map.html"
   ```

3. Add `--exclude "*_test.go"` or another pattern to leave out files, and `--language vi` for Vietnamese labels.

An existing file is never replaced. Choose a new name after a code change. The one exception is `docs/kb/code-map.html` inside the project, for a page that the team shares through Git. The command writes it only when Git tracks every file on the page and the quoted text is committed. Create it only when the user asks for a shared page.

## Report the result

- Give the path of the page, and the numbers of functions, calls and requests.
- `changed_files` counts files whose text no longer matches the map. They are drawn without code. Rebuild the map with `kb:setup` to see them.
- `files_without_folder` counts files of a repository that you left out. That is no problem of the map.
- Tell the user where to start: search for a function or a route, then choose the network view and a direction.
