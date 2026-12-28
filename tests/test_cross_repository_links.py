"""Requests that a user interface sends, and the join with the routes of the servers that answer them."""

import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tools.source_map.__main__ import main
from tools.source_map.adapters import catalog
from tools.source_map.models import BatchFileFacts, CallSite, CallTarget, Diagnostic, FileFacts, HttpCall
from tools.source_map.pipeline.batch import BatchAdapter
from tools.source_map.pipeline.build import build_graph


NODE = os.environ.get("KB_TEST_JSX_NODE")
COMPILER = os.environ.get("KB_TEST_JSX_COMPILER")
GO_HELPER = os.environ.get("KB_TEST_GO_HELPER")
GOROOT = os.environ.get("KB_TEST_GOROOT")

CLIENT = """import axios from "axios";
export const root = () => window.backendUrl;
export const send = (url: string, method: "get" | "post" | "put" = "get", data?: unknown) => {
  const config = { url, method, headers: {} };
  config.headers = { a: 1 };
  return axios(config).catch((error) => axios(error.config));
};
"""


def scan(files, profile="jsx-tsx-compiler", adapters=()):
    """Build a map of a small project with a real compiler, or with the given and the built-in readers."""
    options = {"jsx-tsx-compiler": [f"node={NODE}", f"compiler={COMPILER}"],
               "go-types": [f"helper={GO_HELPER}", f"goroot={GOROOT}"]}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8", newline="\n")
        subprocess.run(["git", "-C", folder, "init", "-q"], check=True)
        subprocess.run(["git", "-C", folder, "add", "."], check=True, capture_output=True)
        adapters = catalog.load_batch_profiles(profile, options[profile], repo_root=root) if profile else adapters
        return build_graph(root, allow=tuple({name.split("/")[0] for name in files}), batch_adapters=adapters)


def requests(files, profile="jsx-tsx-compiler"):
    """Show each request as (place, method, base, address). A trailing "?" marks one of several possible requests."""
    return [(f"{call['path']}:{call['line']}" + ("?" if call.get("conditional") else ""),
             call["method"], call["base"], call["address"]) for call in scan(files, profile)["http_calls"]]


@unittest.skipUnless(NODE and COMPILER, "Provide an approved TypeScript compiler and Node")
class RequestTest(unittest.TestCase):
    def test_bracket_assignment_does_not_keep_a_stale_address(self):
        self.assertEqual(requests({"a.ts": '''import axios from "axios";
const config = {url: "/v1/old", method: "GET"};
config["url"] = "/v1/new";
axios(config);
'''}), [("a.ts:4", "GET", None, None)])

    def test_computed_bracket_assignment_invalidates_possible_properties(self):
        for key, method in [('const key = "url";', "GET"), ('declare const key: string;', None)]:
            with self.subTest(key=key):
                self.assertEqual(requests({"a.ts": 'import axios from "axios";\n'
                    'const config = {url: "/v1/old", method: "GET"};\n' + key + '\n'
                    'config[key] = "/v1/new";\naxios(config);\n'}), [("a.ts:5", method, None, None)])

    def test_axios_combines_base_and_url_at_the_request_boundary(self):
        self.assertEqual(requests({"a.ts": '''import axios from "axios";
axios.get("/v1/items", { baseURL: "https://api.example/" });
axios.get("v1/items", { baseURL: "https://api.example" });
axios.get("/items", { baseURL: "https://api.example/v1///" });
axios.get("https://other.example/v1/items", { baseURL: window.api });
const load = (url: string) => axios.get(url, { baseURL: "https://api.example/" });
load("v1/items");
const origin = "https://other.example";
axios.get(`${origin}/v1/items`, { baseURL: "https://api.example" });
'''}), [("a.ts:2", "GET", "https://api.example", "/v1/items"),
         ("a.ts:3", "GET", "https://api.example", "/v1/items"),
         ("a.ts:4", "GET", "https://api.example", "/v1/items"),
         ("a.ts:5", "GET", "https://other.example", "/v1/items"),
         ("a.ts:7", "GET", "https://api.example", "/v1/items"),
         ("a.ts:9", "GET", "https://other.example", "/v1/items")])

    def test_fetch_and_axios_in_each_form(self):
        self.assertEqual(requests({"a.ts": """import http from "axios";
fetch("/v1/a");
fetch(`/v1/b`, { method: "delete" });
window.fetch("/v1/c", { method: "POST", body: "" });
http.get("/v1/d");
http.patch("/v1/e", {});
http({ url: "/v1/f", method: "put" });
http("/v1/g", { method: "post" });
http.request({ url: "/v1/h" });
http({ baseURL: window.api, url: "/v1/i" });
"""}), [("a.ts:2", "GET", "", "/v1/a"), ("a.ts:3", "DELETE", "", "/v1/b"), ("a.ts:4", "POST", "", "/v1/c"),
        ("a.ts:5", "GET", "", "/v1/d"), ("a.ts:6", "PATCH", "", "/v1/e"), ("a.ts:7", "PUT", "", "/v1/f"),
        ("a.ts:8", "POST", "", "/v1/g"), ("a.ts:9", "GET", "", "/v1/h"), ("a.ts:10", "GET", "window.api", "/v1/i")])

    def test_address_from_constants_and_functions_of_other_files(self):
        self.assertEqual(requests({"src/client.ts": CLIENT, "src/a.ts": """import { root } from "./client";
const ORDERS = "/v1/orders";
const PATHS = { users: "/v1/users" } as const;
const shop = (server: string, code: string) => `${server}/v1/shops/${encodeURIComponent(code)}`;
function load(id: string, query: string) {
  fetch(root() + ORDERS + "/" + id + "?full=1#top");
  fetch(`${shop(root(), id)}/items?${query}`);
  fetch(window.backendUrl + PATHS.users);
  fetch("https://user:se@cret@Shop.example/v1/prices?key=abc");
  fetch(`${window.backendUrl}/v1/orders/${id || ""}/lines${query ? "?a=1" : ""}`);
}
"""})[:5], [("src/a.ts:6", "GET", "window.backendUrl", "/v1/orders/{}"),
            ("src/a.ts:7", "GET", "window.backendUrl", "/v1/shops/{}/items"),
            ("src/a.ts:8", "GET", "window.backendUrl", "/v1/users"),
            ("src/a.ts:9", "GET", "https://shop.example", "/v1/prices"),
            ("src/a.ts:10", "GET", "window.backendUrl", "/v1/orders/{}/lines")])

    def test_encoded_and_unusual_text(self):
        self.assertEqual(requests({"a.ts": """fetch(`/v1/a/${encodeURIComponent("b/c d")}`);
fetch(servers["\u200b"] + "/v1/b");
"""}), [("a.ts:1", "GET", "", "/v1/a/b%2Fc%20d"), ("a.ts:2", "GET", None, None)])

    def test_wrapper_is_recorded_at_the_caller_that_supplies_the_address(self):
        files = {"src/client.ts": CLIENT, "src/billing.ts": """import { root, send } from "./client";
async function change(path: string, method: "post" | "put") {
  return send(`${root()}/v1/billing${path}`, method);
}
export const quote = () => change("/quote", "post");
export const settle = () => change("/settle", "put");
export const list = () => send(root() + "/v1/billing");
"""}
        self.assertEqual(requests(files), [
            ("src/billing.ts:5", "POST", "window.backendUrl", "/v1/billing/quote"),
            ("src/billing.ts:6", "PUT", "window.backendUrl", "/v1/billing/settle"),
            ("src/billing.ts:7", "GET", "window.backendUrl", "/v1/billing"),
            # The source does not show the address of a repeated request, so the retry stays open at its own line.
            ("src/client.ts:6", None, None, None)])
        graph = scan(files)
        nodes = {node["id"]: node["name"] for node in graph["nodes"]}
        self.assertEqual([nodes[call["caller"]] for call in graph["http_calls"][:3]], ["quote", "settle", "list"])

    def test_request_stays_where_its_address_is_when_callers_only_add_run_time_values(self):
        self.assertEqual(requests({"a.ts": """const show = (id: string) => fetch(`/v1/orders/${id}`);
const open = (kind: string, id: string) => fetch(`/v1/${kind}/${id}`);
export function first(id: string) { show(id); open("bills", id); }
export function second(id: string) { show(id + id); open("notes", id); }
"""}), [("a.ts:1", "GET", "", "/v1/orders/{}"), ("a.ts:3", "GET", "", "/v1/bills/{}"),
        ("a.ts:4", "GET", "", "/v1/notes/{}")])

    def test_one_condition_never_mixes_two_requests(self):
        self.assertEqual(requests({"src/client.ts": CLIENT, "src/a.ts": """import { send } from "./client";
export function save(id?: string) {
  const url = id ? `/v1/flow/${id}` : "/v1/flow";
  const method = !id ? "post" : "put";
  send(url, method);
}
"""})[:2], [("src/a.ts:5?", "POST", "", "/v1/flow"), ("src/a.ts:5?", "PUT", "", "/v1/flow/{}")])

    def test_value_with_a_few_fixed_texts_by_its_type(self):
        self.assertEqual(requests({"a.ts": """const load = (kind: "stamp" | "table", id: string) =>
  fetch(`/v1/${kind}s/${id}/${kind}`);
export function run(kinds: ("stamp" | "table")[]) { kinds.forEach((kind) => load(kind, "7")); }
"""}), [("a.ts:3?", "GET", "", "/v1/stamps/7/stamp"), ("a.ts:3?", "GET", "", "/v1/tables/7/table")])

    def test_address_that_the_source_does_not_settle(self):
        files = {"a.ts": """import axios from "axios";
let url = "/v1/a";
fetch(url);
function reassigned(path: string) { path = "/v2" + path; return fetch(path); }
reassigned("/b");
export const card = (props: { uri: string }) => fetch(`${window.api}${props.uri}`);
export const unused = (path: string) => fetch(path);
const spread = (...all: string[]) => target(...all, "/v1/c");
const target = (first: string, second: string) => fetch(second);
const config = { url: "/v1/d", method: "get" };
config.url = "/v1/e";
axios(config);
fetch(`${window.api}/${url}/${url}`);
async function late() { return "/v1/f"; }
fetch(late() as any);
"""}
        self.assertEqual(requests(files), [(f"a.ts:{line}", "GET", None, None) for line in (3, 4, 6, 7, 9, 12, 13, 15)])

    def test_method_that_the_source_does_not_settle(self):
        self.assertEqual(requests({"a.ts": """declare const options: any;
fetch("/v1/a", options);
fetch("/v1/b", { ...options });
fetch("/v1/c", { method: "post", ...options });
fetch("/v1/d", { ...options, method: "post" });
fetch("/v1/e", { "method": "put" });
fetch("/v1/f", { ["met" + "hod"]: "put" });
"""}), [("a.ts:2", None, "", "/v1/a"), ("a.ts:3", None, "", "/v1/b"), ("a.ts:4", None, "", "/v1/c"),
        ("a.ts:5", "POST", "", "/v1/d"), ("a.ts:6", "PUT", "", "/v1/e"), ("a.ts:7", None, "", "/v1/f")])

    def test_other_functions_with_the_same_name_send_nothing(self):
        self.assertEqual(requests({"a.ts": """const axios = { get: (url: string) => url };
function fetch(url: string) { return url; }
fetch("/v1/a");
axios.get("/v1/b");
declare const store: any;
store.fetch("/v1/c");
"""}), [])

    def test_functions_that_call_themselves_do_not_stop_the_scan(self):
        self.assertEqual(requests({"a.ts": """const path = (n: number): string => n ? path(n - 1) : "/v1/a";
const retry = (url: string): any => fetch(url).catch(() => retry(url));
const again = (url: string): any => fetch(url).catch(() => again(url + "/x"));
retry(path(3));
again("/v1/b");
"""})[-4:], [("a.ts:4?", "GET", "", "/v1/a"), ("a.ts:4?", "GET", None, None), ("a.ts:5?", "GET", "", "/v1/b"), ("a.ts:5?", "GET", "", "/v1/b/x")])

    def test_many_ways_to_one_request_do_not_stop_the_scan(self):
        # Every function passes its value on 12 times, which makes 12 to the power of 9 ways to the last one.
        layers = "".join(f"function f{n}(id: string) {{ {f'f{n + 1}(id); ' * 12}}}\n" for n in range(9))
        # Each of these returns one of 12 results, which again lead to 12 others.
        texts = "".join(f"const t{n} = (k: number): string => {'k ? ' + f't{n + 1}(k) : k ? ' * 5}t{n + 1}(1) : '/x';\n"
                        for n in range(9))
        found = requests({"a.ts": layers + "function f9(id: string) { fetch(`/v1/a/${id}`); }\n",
                          "b.ts": texts + 'const t9 = (k: number) => "/v1/b";\nfetch(t0(1));\nfetch("/v1/c");\n'})
        self.assertEqual((found[0], found[-1]), (("a.ts:10", "GET", "", "/v1/a/{}"), ("b.ts:12", "GET", "", "/v1/c")))

    def test_tests_send_nothing_and_do_not_move_a_request(self):
        show = "export const show = (id: string) => fetch(`/v1/orders/${id}`);\n"
        check = 'import { show } from "../src/a";\nshow("order-1");\nfetch("/v1/b");\n'
        self.assertEqual(requests({"src/a.ts": show, "src/a.test.ts": check, "src/a.spec.jsx": check,
                                   "src/__tests__/b.ts": check, "src/latest.ts": show.replace("orders", "bills")}),
                         [("src/a.ts:1", "GET", "", "/v1/orders/{}"), ("src/latest.ts:1", "GET", "", "/v1/bills/{}")])

    def test_file_with_a_syntax_error_sends_nothing(self):
        graph = scan({"a.ts": 'fetch("/v1/a");\nfunction ( {\n', "b.ts": 'fetch("/v1/b");\n'})
        self.assertEqual([call["path"] for call in graph["http_calls"]], ["b.ts"])

    def test_position_counts_bytes_and_points_at_the_call(self):
        text = 'export function run() { const é = "😀"; return fetch("/v1/a"); }\n'
        call = scan({"a.ts": text})["http_calls"][0]
        self.assertEqual((call["line"], call["byte_column"]), (1, text.encode().index(b"fetch") + 1))

    def test_map_says_whether_somebody_looked_for_requests(self):
        self.assertEqual(scan({"a.ts": "export const a = 1;\n"})["http_calls"], [])
        self.assertNotIn("http_calls", scan({"a.ts": 'fetch("/v1/a");\n'}, profile=None))


@unittest.skipUnless(GO_HELPER and GOROOT, "Provide KB_TEST_GO_HELPER and KB_TEST_GOROOT")
class GoRequestTest(unittest.TestCase):
    def test_fixed_addresses_use_the_standard_library_string_transforms(self):
        self.assertEqual(self.sent('''func run() {
http.Get(strings.TrimSpace(" https://api.example/v1/items "))
http.Get(strings.TrimRight("https://api.example///", "/") + "/v1/items")
http.Get("https://api.example/" + strings.TrimLeft("///v1/items", "/"))
http.Get("https://api.example/v1/" + url.QueryEscape("a b+c"))
http.Get("https://api.example/v1/" + url.PathEscape("a b+c"))
http.Get(strings.TrimSuffix("https://api.example/v1/items//", "/"))
http.Get(strings.TrimSpace(" " + "https://api.example/v1/items" + " "))
}
''', ("net/http", "strings", "net/url")), [
            ("2", "GET", "https://api.example", "/v1/items"),
            ("3", "GET", "https://api.example", "/v1/items"),
            ("4", "GET", "https://api.example", "/v1/items"),
            ("5", "GET", "https://api.example", "/v1/a+b%2Bc"),
            ("6", "GET", "https://api.example", "/v1/a%20b+c"),
            ("7", "GET", "https://api.example", "/v1/items/"),
            ("8", "GET", "https://api.example", "/v1/items")])

    def sent(self, body, imports=("net/http",), **files):
        """Read the requests of one file. Line 1 is the first line of the body."""
        head = "package a; import (" + "; ".join(f'"{name}"' for name in imports) + "); "
        project = {"go.mod": "module m\n\ngo 1.26\n", "a/a.go": head + body, **files}
        return [(place.removeprefix("a/a.go:"), *rest) for place, *rest in requests(project, "go-types")]

    def test_each_form_of_the_standard_package(self):
        self.assertEqual(self.sent("""func run(client *http.Client, ctx context.Context) {
	http.NewRequest("PUT", "/v1/a", nil)
	http.NewRequestWithContext(ctx, http.MethodDelete, "http://User:pw@Shop.example/v1/b?key=1#x", nil)
	http.Get("/v1/c")
	http.Head("/v1/d")
	http.Post("/v1/e", "text/plain", nil)
	http.PostForm("/v1/f", nil)
	client.Get("/v1/g")
	http.DefaultClient.PostForm("/v1/h", nil)
	http.NewRequest("", "/v1/i", nil)
	http.NewRequest("TRACE", "/v1/j", nil)
}
""", ("context", "net/http")), [
            ("2", "PUT", "", "/v1/a"), ("3", "DELETE", "http://shop.example", "/v1/b"), ("4", "GET", "", "/v1/c"),
            ("5", "HEAD", "", "/v1/d"), ("6", "POST", "", "/v1/e"), ("7", "POST", "", "/v1/f"), ("8", "GET", "", "/v1/g"),
            ("9", "POST", "", "/v1/h"), ("10", "GET", "", "/v1/i"), ("11", None, "", "/v1/j")])

    def test_client_with_wrappers_and_a_setting(self):
        files = {"b/b.go": """package b

import "github.com/goravel/framework/facades"

type Client struct{ BaseURL string }

func New() *Client {
	cfg := facades.Config()
	return &Client{BaseURL: strings.TrimRight(strings.TrimSpace(cfg.GetString("ORDERS_URL", "")), "/")}
}
""".replace('import "g', 'import "strings"\nimport "g')}
        found = self.sent("""type API struct { *b.Client }
func (a API) do(method, path string) { http.NewRequest(method, a.BaseURL+path, nil) }
func (a API) post(path string) { a.do(http.MethodPost, path) }
func (a API) Pay() { a.post("/v1/pay") }
func (a API) Show(id string) {
	path := "/v1/orders"
	if id != "" {
		path += "?id=" + id
	}
	a.do("GET", path)
	a.do("GET", "/v1/orders/"+url.PathEscape(id)+"?full="+id)
}
""", ("m/b", "net/http", "net/url"), **files)
        self.assertEqual(found, [("4", "POST", "ORDERS_URL", "/v1/pay"), ("10", "GET", "ORDERS_URL", "/v1/orders"),
                                 ("11", "GET", "ORDERS_URL", "/v1/orders/{}")])

    def test_address_from_functions_formats_and_trimmed_text(self):
        self.assertEqual(self.sent("""const root = "/v1"
func server() string { return os.Getenv("SHOP_URL") }
func at(path string) string {
	base := strings.TrimSuffix(server(), "/")
	if base == "" {
		return ""
	}
	return base + "/" + strings.TrimLeft(path, "/")
}
func either(old bool) string { if old { return "/v1/old" }; return "/v1/new" }
func run(id int, name string) {
	http.Get(at("/v1/a"))
	http.Get(fmt.Sprintf("%s%s/items/%d/%s?x=%v", server(), root, id, url.QueryEscape("b/c"), name))
	http.Get(fmt.Sprintf("%s/v1/100%%/%05d", server(), 7))
	http.Get(either(id > 1))
	http.Get((root) + "/" + strconv.Itoa(id) + "/x")
}
""", ("fmt", "net/http", "net/url", "os", "strconv", "strings")), [
            ("12", "GET", "SHOP_URL", "/v1/a"), ("13", "GET", "SHOP_URL", "/v1/items/{}/b%2Fc"), ("14", "GET", "SHOP_URL", "/v1/100%/{}"),
            ("15?", "GET", "", "/v1/new"), ("15?", "GET", "", "/v1/old"), ("16", "GET", "", "/v1/{}/x")])

    def test_base_names_keep_equal_fields_and_variables_apart(self):
        self.assertEqual(self.sent("""type One struct{ URL string }
type Two struct{ URL string }
var Shop = os.Args[0]
func (o One) A() { http.Get(o.URL + "/v1/a") }
func (t *Two) B() { http.Get(t.URL + "/v1/b") }
func C(base string) { http.Get(base + "/v1/c") }
func D() { http.Get(Shop + "/v1/d") }
""", ("net/http", "os")), [("4", "GET", "a.One.URL", "/v1/a"), ("5", "GET", "a.Two.URL", "/v1/b"), ("6", "GET", "a.C.base", "/v1/c"),
                            ("7", "GET", "a.Shop", "/v1/d")])

    def test_value_that_can_change_is_not_followed(self):
        self.assertEqual([line for line, *rest in self.sent("""type C struct{ Path string }
var fixed = "/v1/ok"
func set(c *C) { c.Path = "/v1/x" }
func again(c *C) { c.Path = "/v1/y" }
func field(c *C) { http.Get(c.Path) }
func twice(b bool) { path := "/v1/a"; if b { path = "/v1/b" }; http.Get(path) }
func grown(b bool) { path := "/v1/a"; if b { path += "/more" }; http.Get(path) }
func param(path string) { path = "/v2" + path; http.Get(path) }
func pointer() { path := "/v1/a"; change(&path); http.Get(path) }
func change(path *string) { *path = "/v1/z" }
func pair() (string, error) { return "/v1/a", nil }
func two() { path, _ := pair(); http.Get(path) }
func each(all []string) { for _, path := range all { http.Get(path) } }
func more(all ...string) { http.Get(all[0]) }
func one(path string, rest ...string) { http.Get(path) }
func spread(all []string) { param("/x"); one("/v1/ok", all...) }
func good() { http.Get(fixed) }
func looped(all []string) { path := "/v1/a"; for _, path = range all { }; http.Get(path) }
type P struct{ Name, Path string }
func placed() { p := P{"x", "/v1/ok"}; http.Get(p.Path) }
func open(id string) { http.Get(fixed[:0] + "/" + id + "/" + id) }
""") if rest == ["GET", None, None]], ["5", "6", "7", "8", "9", "12", "13", "14", "18", "21"])

    def test_request_stays_where_its_address_is_when_callers_only_add_run_time_values(self):
        graph = scan({"go.mod": "module m\n\ngo 1.26\n", "a.go": """package m
import "net/http"
type T struct{}
func (T) show(id string) { http.Get("/v1/orders/" + id) }
func open(kind, id string) { func() { http.Get("/v1/" + kind + "/" + id) }() }
func first(id string) { T{}.show(id); open("bills", id) }
func second(id string) { T{}.show(id + id); open("notes", id) }
var start = send("/v1/start")
func send(path string) error { _, err := http.Get(path); return err }
"""}, "go-types")
        names = {node["id"]: node["name"] for node in graph["nodes"]}
        self.assertEqual([(names[call["caller"]], call["line"], call["address"]) for call in graph["http_calls"]], [
            ("show", 4, "/v1/orders/{}"), ("first", 6, "/v1/bills/{}"), ("second", 7, "/v1/notes/{}"), ("start", 8, "/v1/start")])

    def test_only_the_standard_package_counts(self):
        self.assertEqual(self.sent("""type http struct{}
func (http) Get(url string) {}
func run() { http{}.Get("/v1/a"); web.Get("/v1/b"); api.New().Get("/v1/c") }
""", ("example.com/web", "example.com/api")), [])

    def test_tests_and_damaged_functions_send_nothing(self):
        wrapper = "func show(id string) { http.Get(\"/v1/orders/\" + id) }\n"
        self.assertEqual(self.sent(wrapper + "func broken() { http.Get(\"/v1/x\"); show(\"7\"); if { }\n}\n", **{
            "a/a_test.go": 'package a\nimport "net/http"\nfunc check() { show("order-1"); http.Get("/v1/b") }\n'}),
            [("1", "GET", "", "/v1/orders/{}")])

    def test_many_ways_to_one_request_do_not_stop_the_scan(self):
        layers = "".join(f"func f{n}(id string) {{ {f'f{n + 1}(id); ' * 12}}}\n" for n in range(9))
        # Each of these returns one of 16 results, which again lead to 16 others, and many requests ask for them.
        texts = "".join(f"func t{n}(k int) string {{ {f'if k > {n} {{ return t{n + 1}(k) }}; ' * 15}return t{n + 1}(k) }}\n" for n in range(12))
        first, *others = self.sent(layers + 'func f9(id string) { http.Get("/v1/a/" + id) }\n' + texts
                                   + f'func t12(k int) string {{ return "/v1/b" + t0(k) }}\nfunc run() {{ {"http.Get(t0(1)); " * 100} }}\n')
        self.assertEqual((first, set(others), len(others)), (("10", "GET", "", "/v1/a/{}"), {("24", "GET", None, None)}, 100))


PROJECT = {"src/app.demo": "send() and send()\nand send()\n", "src/a.ts": 'import { b } from "./b";\nb();\n',
           "src/b.ts": "export function b() {}\n"}


def project(routes=(), calls=None):
    """Build a map of the same small project with routes and their handlers, and one function that sends the requests."""
    def extract(sources):
        declarations = [("function", "screen", 1), *(("route", name, 1) for name in routes),
                        *(("function", f"handle{number}", 1) for number, _ in enumerate(routes, 1))]
        sites = [CallSite(number, None, f"handle{number}", 1, 1, 1, "route_handler") for number, _ in enumerate(routes, 1)]
        facts = FileFacts("demo", declarations, call_sites=sites, diagnostics=[Diagnostic("note", 1, 1)],
                          http_calls=None if calls is None else [HttpCall(0, 1, 1, *call) for call in calls])
        targets = tuple(CallTarget("src/app.demo", number + len(routes)) for number, _ in enumerate(routes, 1))
        if calls:
            # The source text at the place of the first request names a function of a library.
            sites.append(CallSite(0, None, "send", 1, 1, 1))
        extra = len(sites) - len(targets)
        return {"src/app.demo": BatchFileFacts(facts, targets + (None,) * extra, (None,) * len(targets) + ("external_target",) * extra)}

    return scan(PROJECT, profile=None, adapters=(BatchAdapter("demo", frozenset({".demo"}), extract),))


class LinkTest(unittest.TestCase):
    def test_aspnet_route_precedence_keeps_optional_segments_and_constraints(self):
        from tools.source_map.link import _receivers
        self.assertEqual(_receivers([
            ("GET", "/x/{id?}", "optional", {"ignore_case": True}),
            ("GET", "/x", "literal", {"ignore_case": True})], "GET", "/x"), (["literal"], True))
        routes = [("GET", "/x/{id}", "integer", {"ignore_case": True, "accepts": {"id": "integer"}}),
                  ("GET", "/x/{slug}", "unconstrained", {"ignore_case": True})]
        self.assertEqual(_receivers(routes, "GET", "/x/1"), (["integer"], True))
        self.assertEqual(_receivers(routes, "GET", "/x/new"), (["unconstrained"], True))
        self.assertEqual(_receivers(routes, "GET", "/x/{}"), (["unconstrained", "integer"], False))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def link(self, maps, connections, **more):
        """Run the command and return the joined map with the printed summary."""
        for name, graph in maps.items():
            (self.folder / f"{name}.json").write_text(json.dumps(graph), encoding="utf-8")
        config = {"repositories": {name: f"{name}.json" for name in maps}, "connections": connections, **more}
        (self.folder / "links.json").write_text(json.dumps(config), encoding="utf-8")
        output = self.folder / "joined.json"
        output.unlink(missing_ok=True)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            main(["link", "--config", str(self.folder / "links.json"), "--output", str(output)])
        return json.loads(output.read_text(encoding="utf-8")), json.loads(printed.getvalue())

    def outcome(self, routes, method, address, prefix=""):
        """Link one request and name the route, or the reason with its candidates."""
        graph, _ = self.link({"web": project(calls=[(method, "api", address)]), "shop": project(routes)},
                             [{"from": "web", "base": "api", "to": "shop", "prefix": prefix}])
        names = {node["id"]: node["name"] for node in graph["nodes"]}
        linked = [names[edge["target"]] for edge in graph["edges"] if edge["relation"] == "requests"]
        call, = graph["http_calls"]
        self.assertEqual(call["resolution"], "resolved" if linked else "unresolved")
        return linked[0] if linked else (call["reason"], *(names[name] for name in call.get("candidates", ())))

    def test_rules_of_asp_net_decide_where_a_request_fits(self):
        def fits(routes, address, **rules):
            graph = project(routes)
            for node in graph["nodes"]:
                if node["kind"] == "route":
                    node.update({"ignore_case": True, **rules})
            joined, _ = self.link({"web": project(calls=[("GET", "api", address)]), "shop": graph},
                                  [{"from": "web", "base": "api", "to": "shop"}])
            names = {node["id"]: node["name"] for node in joined["nodes"]}
            call, = joined["http_calls"]
            return next((names[edge["target"]] for edge in joined["edges"] if edge["relation"] == "requests"), call.get("reason"))

        # Upper and lower case are equal, but only for a server that says so.
        self.assertEqual(fits(["GET /api/Orders/Open"], "/API/orders/open/"), "GET /api/Orders/Open")
        self.assertEqual(self.outcome(["GET /api/Orders"], "GET", "/api/orders"), ("no_route",))
        # The last parts can be left out.
        for address in ("/Home/Index", "/home/index/{}", "/home/index/7"):
            self.assertEqual(fits(["GET /Home/Index/{id?}"], address), "GET /Home/Index/{id?}")
        self.assertEqual(fits(["GET /Home/Index/{id?}"], "/home"), "no_route")
        self.assertEqual(fits(["GET /{id?}"], "/"), "GET /{id?}")
        # A rest takes any number of parts, and every other route comes first.
        several = ["GET /files/{*path}", "GET /files/{id}", "GET /files/v{version}", "GET /files/all"]
        for address, route in (("/files", 0), ("/files/a/b", 0), ("/files/x", 1), ("/files/v2", 2), ("/files/v{}", 2), ("/files/all", 3)):
            self.assertEqual(fits(several, address), several[route], address)
        # A parameter can refuse a text.
        for kind, good, bad in (("integer", "12", "new"), ("guid", "0f8fad5b-d9cb-469f-a165-70867728950e", "x"), ("boolean", "True", "1"),
                                ("letters", "abc", "a1"), ("version", "1.0", "x")):
            self.assertEqual(fits(["GET /a/{id}"], f"/a/{good}", accepts={"id": kind}), "GET /a/{id}", kind)
            self.assertEqual(fits(["GET /a/{id}"], f"/a/{bad}", accepts={"id": kind}), "no_route", kind)
        self.assertEqual(fits(["GET /a/{id}"], "/a/{}", accepts={"id": "integer"}), "uncertain_route")
        self.assertEqual(fits(["GET /a/{id}"], "/a/x", accepts={"id": "other"}), "uncertain_route")
        self.assertEqual(fits(["GET /a/{id}"], "/a/x-{}", accepts={"id": "integer"}), "uncertain_route")
        self.assertEqual(fits(["GET /a/v{id}"], "/a/vx", accepts={"id": "version"}), "no_route")

    def test_one_repository_can_hold_the_sender_and_the_server(self):
        graph, summary = self.link({"shop": project(["GET /orders"], [("GET", "http://orders", "/orders")])},
                                   [{"from": "shop", "base": "http://orders", "to": "shop"}])
        names = {node["id"]: node["name"] for node in graph["nodes"]}
        self.assertEqual([(names[edge["source"]], names[edge["target"]]) for edge in graph["edges"] if edge["relation"] == "requests"],
                         [("screen", "GET /orders")])

    def test_suggestion_ignores_case_where_the_server_does(self):
        shop = project(["GET /api/Orders/{id}"])
        for node in shop["nodes"]:
            node["ignore_case"] = True
        _, summary = self.link({"web": project(calls=[("GET", "api", "/orders/{}")]), "shop": shop}, [])
        self.assertEqual(summary["not_connected"][0]["suggestion"], {"to": "shop", "prefix": "/api", "would_link": 1})

    def test_request_reaches_the_code_behind_the_route(self):
        web = project(calls=[("POST", "api", "/v1/orders/{}/pay")])
        shop = project(["GET /v1/orders", "POST /v1/orders/{id}/pay"])
        graph, summary = self.link({"web": web, "shop": shop}, [{"from": "web", "base": "api", "to": "shop"}])
        output = str(self.folder / "joined.json")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            main(["query", "--graph", output, "--symbol", "POST /v1/orders/{id}/pay", "--relation", "requests"])
        found, = json.loads(printed.getvalue())["matches"]
        sender, = found["incoming"]
        self.assertEqual((sender["neighbor"]["name"], sender["neighbor"]["repository"], sender["edge"]["path"],
                          sender["edge"]["line"], found["node"]["repository"]),
                         ("screen", "web", "web/src/app.demo", 1, "shop"))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            main(["walk", "--graph", output, "--seed", sender["neighbor"]["id"], "--relation", "requests",
                  "--relation", "calls"])
        self.assertEqual([entry["node"]["name"] for entry in json.loads(printed.getvalue())["nodes"]],
                         ["screen", "POST /v1/orders/{id}/pay", "handle2"])
        self.assertEqual(summary["connections"], [
            {"from": "web", "base": "api", "to": "shop", "prefix": "", "requests": 1, "linked": 1}])
        self.assertEqual(summary["repositories"], {
            "web": {"requests": 1, "routes": 0, "routes_requested": 0},
            # Nobody looked for requests in this one, which differs from none.
            "shop": {"requests": None, "routes": 2, "routes_requested": 1}})

    def test_route_that_a_router_would_pick(self):
        flows = ["GET /v1/flow/{id}", "GET /v1/flow/dashboard", "ANY /v1/logout", "GET /v1/list/", "GET /v1/both",
                 "GET /v1/both/", "GET /a/{x}/c", "GET /a/b/{y}", "GET /"]
        self.assertEqual(self.outcome(flows, "GET", "/a//c"), ("no_route",))
        for method, address, expected in (
                ("GET", "/v1/flow/{}", ("uncertain_route", "GET /v1/flow/{id}", "GET /v1/flow/dashboard")),
                ("GET", "/v1/flow/dashboard", "GET /v1/flow/dashboard"),
                ("GET", "/v1/flow/new", "GET /v1/flow/{id}"), ("GET", "/v1/flow/x-{}", "GET /v1/flow/{id}"),
                ("PUT", "/v1/logout", "ANY /v1/logout"), ("GET", "/v1/list", "GET /v1/list/"),
                ("GET", "/v1/flow/dashboard/", "GET /v1/flow/dashboard"), ("GET", "/v1/both", "GET /v1/both"),
                ("GET", "/v1/both/", "GET /v1/both/"), ("GET", "/a/b/c", "GET /a/b/{y}"),
                ("POST", "/v1/flow/{}", ("no_route",)), ("GET", "/v1/flow", ("no_route",)),
                ("GET", "/v1/flow/{}/x", ("no_route",)), ("GET", "/v1/flow//", ("no_route",))):
            with self.subTest(f"{method} {address}"):
                self.assertEqual(self.outcome(flows, method, address), expected)

    def test_request_that_could_reach_several_routes_is_not_linked(self):
        routes = ["GET /v1/doc/{id}/tables", "GET /v1/doc/{id}/stamps", "POST /v1/doc/{id}/tables", "GET /v1/a.b", "GET /v1/axb"]
        tables, stamps, save, dotted, _ = routes
        for method, address, expected in (
                ("GET", "/v1/doc/{}/{}", ("uncertain_route", tables, stamps)),
                ("GET", "/v1/doc/{}/{}s", ("uncertain_route", tables, stamps)),
                ("GET", "/v1/doc/{}/t{}", ("uncertain_route", tables)), (None, "/v1/doc/7/tables", ("uncertain_route", tables, save)),
                (None, "/v1/doc", ("no_route",)), ("GET", "/v1/{}c", ("no_route",)), ("GET", "/v1/a.{}", ("uncertain_route", dotted))):
            with self.subTest(f"{method} {address}"):
                self.assertEqual(self.outcome(routes, method, address), expected)
        self.assertEqual(self.outcome(["GET /v1/a", "GET /v1/a"], "GET", "/v1/a"), ("uncertain_route", "GET /v1/a", "GET /v1/a"))

    def test_dynamic_route_candidates_respect_static_precedence(self):
        routes = ["GET /a/{x}/c", "GET /a/b/{y}"]
        self.assertEqual(self.outcome(routes, "GET", "/a/{}/c"), ("uncertain_route", *routes))
        self.assertEqual(self.outcome(routes, "GET", "/a/b/{}"), routes[1])

    def test_prefix_that_the_server_address_already_contains(self):
        self.assertEqual(self.outcome(["GET /v1/a"], "GET", "/a", "/v1"), "GET /v1/a")
        self.assertEqual(self.outcome(["GET /v1/a"], "GET", "/v1/a", "/v1"), ("no_route",))

    def test_every_request_has_one_outcome_and_missing_routes_are_listed(self):
        calls = [("GET", "api", "/v1/a", True), ("GET", "api", "/v1/{}", True), ("GET", "api", "/v2/a"),
                 (None, "api", "/v1/a"), ("GET", None, None), ("GET", "other", "/v1/a"), ("GET", "", "/v9")]
        graph, summary = self.link({"web": project(calls=calls), "shop": project(["GET /v1/a", "GET /v1/b"])},
                                   [{"from": "web", "base": "api", "to": "shop"}])
        self.assertEqual([call.get("reason", "linked") for call in graph["http_calls"]], [
            "linked", "uncertain_route", "no_route", "uncertain_route", "dynamic_address", "not_connected", "not_connected"])
        self.assertEqual([edge.get("conditional") for edge in graph["edges"] if edge["relation"] == "requests"], [True])
        self.assertEqual(summary["connections"], [{"from": "web", "base": "api", "to": "shop", "prefix": "", "requests": 4,
                                                   "linked": 1, "no_route": 1, "uncertain_route": 2}])
        self.assertEqual(summary["no_route"], [{"at": "web/src/app.demo:1", "request": "GET /v2/a", "to": "shop"}])
        self.assertEqual(summary["dynamic_address"], {"web": 1})

    def test_unknown_server_address_gets_a_suggestion_and_no_link(self):
        calls = [("GET", "api", "/orders"), ("GET", "api", "/orders/{}"), ("GET", "api", "/v1/orders"), ("GET", "", "/zzz")]
        graph, summary = self.link({"web": project(calls=calls), "shop": project(["GET /v1/orders", "GET /v1/orders/{id}"]),
                                    "mail": project(["GET /v1/orders"])}, [])
        self.assertEqual(summary["not_connected"], [
            {"from": "web", "base": "api", "requests": 3, "suggestion": {"to": "shop", "prefix": "/v1", "would_link": 2}},
            {"from": "web", "base": "", "requests": 1, "suggestion": None}])
        self.assertEqual([edge for edge in graph["edges"] if edge["relation"] == "requests"], [])

    def test_joined_map_keeps_every_fact_of_each_map_apart(self):
        web, shop = project(calls=[]), project(["GET /v1/a"], calls=[])
        graph, _ = self.link({"web": web, "shop": shop}, [])
        for key in ("nodes", "edges", "call_sites", "diagnostics"):
            self.assertEqual(len(graph[key]), len(web[key]) + len(shop[key]), key)
        ids = [node["id"] for node in graph["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(edge[end] in set(ids) for edge in graph["edges"] for end in ("source", "target")))
        self.assertTrue(all(site["caller"] in set(ids) for site in graph["call_sites"]))
        self.assertEqual({node["path"].split("/")[0] for node in graph["nodes"]}, {"web", "shop"})
        self.assertEqual({entry["path"] for entry in graph["diagnostics"]}, {"web/src/app.demo", "shop/src/app.demo"})
        imports = [entry for node in graph["nodes"] for entry in node.get("module_references", ())]
        self.assertEqual({entry["target_path"] for entry in imports}, {"web/src/b.ts", "shop/src/b.ts"})
        kept = graph["provenance"]["repositories"]
        self.assertEqual({name: entry["provenance"] for name, entry in kept.items()},
                         {"web": web["provenance"], "shop": shop["provenance"]})
        self.assertEqual(graph["provenance"]["sources"]["web/src/b.ts"], web["provenance"]["sources"]["src/b.ts"])

    def test_same_maps_give_the_same_bytes_and_no_file_is_replaced(self):
        maps = {"web": project(calls=[("GET", "api", "/v1/a")]), "shop": project(["GET /v1/a"])}
        connections = [{"from": "web", "base": "api", "to": "shop"}]
        self.link(maps, connections)
        first = (self.folder / "joined.json").read_bytes()
        self.link(maps, connections)
        self.assertEqual((self.folder / "joined.json").read_bytes(), first)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["link", "--config", str(self.folder / "links.json"), "--output", str(self.folder / "joined.json")])
        self.assertEqual((self.folder / "joined.json").read_bytes(), first)

    def test_unusable_connection_files_are_refused(self):
        maps = {"web": project(calls=[]), "shop": project(["GET /v1/a"])}
        good = {"from": "web", "base": "api", "to": "shop"}
        for reason, connections, more in (
                ("unknown repository", [{**good, "to": "mail"}], {}), ("unknown repository", [{**good, "from": "mail"}], {}),
                ("prefix", [{**good, "prefix": "v1"}], {}), ("prefix", [{**good, "prefix": "/v1/"}], {}),
                ("connection", [{"from": "web", "to": "shop"}], {}), ("connection", [{**good, "url": "x"}], {}),
                ("twice", [good, {**good, "prefix": "/v1"}], {}), ("connection", ["web"], {}),
                ("repositories", [], {"repositories": {}}), ("repositories", [], {"repositories": {"a/b": "web.json"}}),
                ("repositories", [], {"repositories": ["web.json"]}), ("only", [], {"other": 1}),
                ("source map", [], {"repositories": {"web": "links.json"}}),
                ("No such file", [], {"repositories": {"web": "none.json"}})):
            with self.subTest(reason=reason, connections=connections, more=more):
                errors = io.StringIO()
                with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                    self.link(maps, connections, **more)
                self.assertIn(reason, errors.getvalue())
                self.assertFalse((self.folder / "joined.json").exists())

    def page(self, *repositories, name="page.html"):
        """Draw the joined map and return the data inside the page."""
        output = self.folder / name
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            main(["view", "--graph", str(self.folder / "joined.json"), "--output", str(output),
                  *(part for entry in repositories for part in ("--repo", entry))])
        self.result = json.loads(printed.getvalue())
        return json.loads(re.search(r'id="data">(.*?)</script>', output.read_text(encoding="utf-8"), re.S)[1])

    def checkouts(self, *names):
        """Write the files of the mapped project once for each repository."""
        for name in names:
            for path, text in PROJECT.items():
                (self.folder / name / path).parent.mkdir(parents=True, exist_ok=True)
                (self.folder / name / path).write_text(text, encoding="utf-8", newline="\n")
        return [f"{name}={self.folder / name}" for name in names]

    def test_page_draws_each_repository_and_the_requests_between_them(self):
        calls = [("GET", "api", "/v1/a"), ("GET", "api", "/v1/{}"), (None, "api", "/v2"), ("GET", None, None), ("GET", "x", "/v1/a")]
        self.link({"web": project(calls=calls), "shop": project(["GET /v1/a", "GET /v1/b"])},
                  [{"from": "web", "base": "api", "to": "shop"}])
        data = self.page(*self.checkouts("web", "shop"))
        names = [f"{data['files'][entry['file']]['path'].split('/')[0]} {entry['name']}" for entry in data["functions"]]
        sent = [data["calls"][number] for number in data["requests"]]
        # The line is known, but the text at its start names the function that sends, not the route.
        self.assertEqual([(names[source], names[target], *place) for source, target, *place in sent],
                         [("web screen", "shop GET /v1/a", 1, 0, 0)])
        self.assertIn(("shop GET /v1/a", "shop handle1"), {(names[source], names[target]) for source, target, *_ in data["calls"]})
        self.assertEqual([(names[source], *rest) for source, *rest in data["open_requests"]], [
            ("web screen", 1, "GET /v1/{}", "uncertain_route", 2), ("web screen", 1, "? /v2", "no_route", 0),
            ("web screen", 1, "GET", "dynamic_address", 0), ("web screen", 1, "GET x/v1/a", "not_connected", 0)])
        self.assertEqual(data["repositories"], ["shop", "web"])
        self.assertEqual({entry["path"]: entry["text"] for entry in data["files"]},
                         {f"{name}/{path}": PROJECT[path] for name in ("web", "shop") for path in PROJECT})
        self.assertEqual((self.result["requests"], self.result["open_requests"], self.result["changed_files"]), (1, 4, 0))
        self.assertEqual(self.result["calls"] + 1, len(data["calls"]))

    def test_page_of_one_repository_has_no_requests(self):
        (self.folder / "joined.json").write_text(json.dumps(project(["GET /v1/a"], calls=[("GET", "api", "/v1/a")])), encoding="utf-8")
        data = self.page(self.checkouts("shop")[0].partition("=")[2])
        self.assertEqual((data["repositories"], data["requests"], data["open_requests"]), ([], [], []))

    def test_page_reads_a_file_only_from_its_own_repository(self):
        self.link({"web": project(calls=[]), "shop": project()}, [])
        web, shop = self.checkouts("web", "shop")
        (self.folder / "web/src/b.ts").write_text("export function changed() {}\n", encoding="utf-8")
        files = self.page(web)["files"]
        shown = {entry["path"]: entry["text"] is not None for entry in files}
        # One file changed. The other repository was left out on purpose, which is something else.
        self.assertEqual((self.result["changed_files"], self.result["files_without_folder"]), (1, len(PROJECT)))
        self.assertEqual({entry["path"].split("/")[0] for entry in files if entry["omitted"]}, {"shop"})
        self.assertEqual(shown, {f"{name}/{path}": name == "web" and path != "src/b.ts" for name in ("web", "shop") for path in PROJECT})
        # A path that climbs from one repository into another one is not read, although the file is there.
        joined = self.folder / "joined.json"
        joined.write_text(joined.read_text(encoding="utf-8").replace("web/src/a.ts", "web/../shop/src/a.ts"), encoding="utf-8")
        self.assertNotIn(PROJECT["src/a.ts"], [entry["text"] for entry in self.page(web, name="second.html")["files"]])

    def test_page_refuses_unclear_folders_and_places_inside_a_repository(self):
        self.link({"web": project(calls=[]), "shop": project()}, [])
        web, shop = self.checkouts("web", "shop")
        (self.folder / "shop/docs/kb").mkdir(parents=True)
        for reason, repositories, name in (
                ("NAME=FOLDER", [web.partition("=")[2]], "page.html"), ("NAME=FOLDER", ["mail" + web[3:]], "page.html"),
                ("twice", [web, web], "page.html"), ("outside", [web, shop], "shop/page.html"),
                ("outside", [web, shop], "shop/docs/kb/code-map.html")):
            with self.subTest(reason=reason, name=name):
                errors = io.StringIO()
                with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                    self.page(*repositories, name=name)
                self.assertIn(reason, errors.getvalue())
                self.assertFalse((self.folder / name).exists())
        (self.folder / "joined.json").write_text(json.dumps(project()), encoding="utf-8")
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            self.page(web.partition("=")[2], shop.partition("=")[2])
        self.assertIn("one repository", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
