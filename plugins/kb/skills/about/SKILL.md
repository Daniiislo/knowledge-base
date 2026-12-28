---
name: about
description: Show what the Knowledge Base plugin provides.
disable-model-invocation: true
---

# About Knowledge Base

When explicitly invoked, return the following text without adding project-specific information:

**Knowledge Base (kb), v0.2.0 Windows preview**

Knowledge Base helps AI coding agents navigate a project and understand the rules behind it.

| Command | Use it to |
| --- | --- |
| `kb:setup` | check the tools for the approved folders, ask before getting a missing one, and create the source map |
| `kb:init` | create or replace the source map when the tools are there |
| `kb:trace` | find a function or route, see who calls it and follow what it reaches |
| `kb:link` | join the maps of several repositories by their HTTP requests |
| `kb:view` | draw a map as one private page |
| `kb:build-knowledge` | build reviewed knowledge pages from approved code and documents |
| `kb:ask` | answer a question from the reviewed knowledge, with sources |
| `kb:curate` | find knowledge whose evidence changed and prepare a reviewed update |
| `kb:about` | show this list |

`kb:setup` and `kb:init` need Windows x64 and Python 3.14. C# and TSX are their end-to-end tested paths. `kb:trace`, `kb:link` and `kb:view` read a finished map and need only Python 3.11 or later. The knowledge commands are candidates and not accepted yet.

Do not use tools, run commands, read or modify project files, or send project content.
