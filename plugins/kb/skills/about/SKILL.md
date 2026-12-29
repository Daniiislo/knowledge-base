---
name: about
description: Show what the Knowledge Base plugin provides.
disable-model-invocation: true
---

# About Knowledge Base

When explicitly invoked, return the following text in the user's language, without adding project-specific information:

**Knowledge Base (kb), v0.2.0 Windows preview**

Turns the code and documents of a project into a Knowledge Base of its business rules, each with its source, that you can ask. Start with `kb:init`.

| Command | Use it to |
| --- | --- |
| `kb:init` | create the Knowledge Base, continue after an interruption, build more areas, or create only the source map |
| `kb:ask` | ask a question and get an answer with sources |
| `kb:update` | bring it up to date after changes, add documents, record decisions, or correct a rule |
| `kb:trace` | find a function or route in the source map, see who calls it and what it reaches |
| `kb:view` | draw a source map as one private page |
| `kb:link` | join the source maps of several repositories by their HTTP requests |
| `kb:about` | show this list |

`kb:init` needs Windows x64, Git and 64-bit Python 3.14. `kb:trace`, `kb:link` and `kb:view` need Python 3.11 or later. `kb:ask` needs none of them.

Do not use tools, run commands, read or modify project files, or send project content.
