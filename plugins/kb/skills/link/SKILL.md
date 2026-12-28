---
name: link
description: Use when explicitly asked to join the source maps of several repositories, so that HTTP requests of one lead to the routes of another.
disable-model-invocation: true
---

# Join the maps of several repositories

A user interface and its servers often live in separate repositories. This command joins their finished maps by HTTP address. It opens no repository and changes none of the maps.

A joined map is as private as the most private repository in it. Keep it, and the connection file, in a private folder outside all of them.

## Prepare

1. Ask which repositories belong together and where their maps are, usually `docs/kb/source-map.json` in each. A repository without a map needs `kb:setup` first.
2. Ask for the private folder. Write `links.json` there, with a short name for each map and no connection yet:

   ```json
   {"repositories": {"web": "/work/web/docs/kb/source-map.json", "orders": "/work/orders/docs/kb/source-map.json"}}
   ```

## Connect

Use a trusted Python 3.11 or later outside the projects. Resolve `run.py` relative to **this installed SKILL.md**, quote every path and make every path absolute.

1. Look first. Without `--output` the command writes nothing:

   ```text
   python -I -S "<installed skill directory>/run.py" --config "<private folder>/links.json"
   ```

2. `not_connected` lists each server address that the code uses, as `base`, with a suggestion: the repository, the `prefix` and the number of requests that it would link. Show the list and ask the user which server answers at each address. A suggestion is only a count of matching addresses. An address of a service outside these repositories stays unconnected.
3. Add only the connections that the user confirms, with `base` copied exactly. `prefix` is a path that the address setting already contains; leave it out when there is none:

   ```json
   "connections": [{"from": "web", "base": "window.backendUrl", "to": "orders", "prefix": "/v1"}]
   ```

4. Run the command again and check the numbers. Then write the joined map to a new file:

   ```text
   python -I -S "<installed skill directory>/run.py" --config "<private folder>/links.json" --output "<private folder>/joined.json"
   ```

## Report the result

- For each connection, give the requests found and linked.
- List `no_route` entries as leads, not as errors. The maps can describe different versions, or the server can register the route in a way that its map reports as `dynamic_route`.
- `uncertain_route` means that several routes can receive a request. `dynamic_address` means that the source does not settle the address.
- `requests` is null for a repository whose map does not look for requests. That differs from zero.
- After a code change, rebuild the map of that repository and join again. Use `kb:trace` to follow a request and `kb:view` to draw the result.
