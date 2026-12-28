"""Go declarations, calls and module boundaries through the public build path."""

import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tools.source_map.__main__ import main
from tools.source_map.adapters import catalog
from tools.source_map.pipeline.build import build_graph


HELPER = os.environ.get("KB_TEST_GO_HELPER", "")
GOROOT = os.environ.get("KB_TEST_GOROOT", "")
NEEDS_GO = unittest.skipUnless(HELPER and GOROOT, "Provide KB_TEST_GO_HELPER and KB_TEST_GOROOT")
OPTIONS = ["helper=" + HELPER, "goroot=" + GOROOT]

ORDER = """package order

import "errors"

type Status string

type Alias = Status

const Pending Status = "pending"

var ErrClosed = errors.New("closed")

type Order struct {
	Status Status
}

type Store interface {
	Save(o *Order) error
}

type Service struct {
	store Store
}

func NewService(store Store) *Service { return &Service{store: store} }

func (s *Service) Pay(o *Order) error {
	if err := check(o); err != nil {
		return err
	}
	return s.store.Save(o)
}

func check(o *Order) error { return nil }
"""

HANDLER = """package handler

import (
	"fmt"

	"example.com/shop/order"
	"github.com/acme/web"
)

type Handler struct{ service *order.Service }

func (h *Handler) Pay(c web.Context, done func()) {
	o := &order.Order{Status: order.Status("new")}
	if err := h.service.Pay(o); err != nil {
		fmt.Println(len(err.Error()))
		c.Abort()
		web.Log(err)
	}
	func() { order.NewService(nil) }()
	done()
}
"""

SHOP = {"go.mod": "module example.com/shop\n\ngo 1.26\n", "order/order.go": ORDER, "handler/handler.go": HANDLER}


CONTROLLERS = """package controllers

import "github.com/goravel/framework/contracts/http"

type OrderController struct{}

func (c *OrderController) Index(ctx http.Context) http.Response { return nil }
func (c *OrderController) Store(ctx http.Context) http.Response { return nil }
func (c *OrderController) Show(ctx http.Context) http.Response { return nil }

func Health(ctx http.Context) http.Response { return nil }
"""

ROUTE_IMPORTS = """package routes

import (
	"m/app/controllers"

	"github.com/goravel/framework/contracts/http"
	"github.com/goravel/framework/contracts/route"
	"github.com/goravel/framework/facades"
)

var _ http.Context
var _ route.Router
var _ = facades.Route
var _ controllers.OrderController

"""


@contextlib.contextmanager
def repository(files):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        for name, body in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(root), "add", "--", *files], check=True, capture_output=True)
        yield root


def scan(files, *, allow=(".",), options=()):
    """Build a graph for every top-level entry unless a test names a smaller scope."""
    with repository(files) as root:
        scope = tuple(sorted({name.split("/")[0] for name in files})) if allow == (".",) else allow
        adapters = catalog.load_batch_profiles("go-types", [*OPTIONS, *options], repo_root=root)
        return build_graph(root, allow=scope, batch_adapters=adapters)


def calls(graph):
    """Return each resolved call as (caller, target path, target)."""
    names = {node["id"]: node.get("qualified_name", node["name"]) for node in graph["nodes"]}
    paths = {node["id"]: node.get("path") for node in graph["nodes"]}
    return sorted((names[edge["source"]], paths[edge["target"]], names[edge["target"]])
                  for edge in graph["edges"] if edge["relation"] == "calls")


def related(graph, relation):
    """Return each edge of one relation as (source, target), by qualified name."""
    names = {node["id"]: node.get("qualified_name", node["name"]) for node in graph["nodes"]}
    return sorted((names[edge["source"]], names[edge["target"]])
                  for edge in graph["edges"] if edge["relation"] == relation)


def routed(body, **files):
    """Build a graph for one route file and return it with each route as (name, handler or reason, conditional)."""
    graph = scan({"go.mod": "module m\n", "app/controllers/order.go": CONTROLLERS,
                  "routes/api.go": ROUTE_IMPORTS + body, **{name.replace("__", "/") + ".go": text for name, text in files.items()}})
    names = {node["id"]: node.get("qualified_name", node["name"]).removeprefix("m/app/") for node in graph["nodes"]}
    targets = {(edge["source"], edge["line"], edge["byte_column"]): names[edge["target"]]
               for edge in graph["edges"] if edge["relation"] == "calls"}
    return graph, sorted(
        (names[site["caller"]], targets.get((site["caller"], site["line"], site["byte_column"]), site.get("reason")),
         site.get("conditional", False)) for site in graph["call_sites"] if site.get("kind") == "route_handler")


def reasons(graph):
    return sorted((site["name"], site["reason"]) for site in graph["call_sites"] if site["resolution"] == "unresolved")


def diagnostics(graph):
    return sorted((entry["path"], entry["reason"]) for entry in graph["diagnostics"])


@NEEDS_GO
class GoDeclarationTest(unittest.TestCase):
    def test_declarations_keep_kind_owner_and_line(self):
        graph = scan(SHOP)
        nodes = {node["id"]: node for node in graph["nodes"]}
        found = {(node["kind"], node["qualified_name"], node["line"])
                 for node in graph["nodes"] if node.get("path") == "order/order.go" and node["kind"] != "file"}
        package = "example.com/shop/order"
        self.assertEqual(found, {
            ("type", f"{package}.Status", 5), ("type_alias", f"{package}.Alias", 7),
            ("constant", f"{package}.Pending", 9), ("variable", f"{package}.ErrClosed", 11),
            ("struct", f"{package}.Order", 13), ("field", f"{package}.Order.Status", 14),
            ("interface", f"{package}.Store", 17), ("method", f"{package}.Store.Save", 18),
            ("struct", f"{package}.Service", 21), ("field", f"{package}.Service.store", 22),
            ("function", f"{package}.NewService", 25), ("method", f"{package}.Service.Pay", 27),
            ("function", f"{package}.check", 34),
        })
        owned = {(nodes[edge["source"]]["name"], edge["relation"], nodes[edge["target"]]["name"])
                 for edge in graph["edges"] if edge["relation"] in ("field", "method")
                 and edge["path"] == "order/order.go"}
        self.assertEqual(owned, {("Order", "field", "Status"), ("Store", "method", "Save"),
                                 ("Service", "field", "store"), ("Service", "method", "Pay")})

    def test_imports_and_packages_are_namespaces(self):
        graph = scan(SHOP)
        nodes = {node["id"]: node for node in graph["nodes"]}
        imported = {nodes[edge["target"]]["name"] for edge in graph["edges"]
                    if edge["relation"] == "imports" and edge["path"] == "handler/handler.go"}
        self.assertEqual(imported, {"fmt", "example.com/shop/order", "github.com/acme/web"})
        members = {nodes[edge["target"]]["name"] for edge in graph["edges"] if edge["relation"] == "contains"
                   and nodes[edge["source"]]["kind"] == "namespace"
                   and nodes[edge["source"]]["name"] == "example.com/shop/order"}
        self.assertEqual(members, {"Status", "Alias", "Pending", "ErrClosed", "Order", "Store", "Service",
                                   "NewService", "check"})

    def test_go_mod_declares_its_module(self):
        graph = scan(SHOP)
        self.assertIn(("module", "example.com/shop", "go.mod"),
                      {(node["kind"], node["name"], node.get("path")) for node in graph["nodes"]})


@NEEDS_GO
class GoCallTest(unittest.TestCase):
    def test_calls_reach_exact_declarations_across_packages(self):
        order, handler = "example.com/shop/order", "example.com/shop/handler"
        self.assertEqual(calls(scan(SHOP)), [
            (f"{handler}.Handler.Pay", "order/order.go", f"{order}.NewService"),
            (f"{handler}.Handler.Pay", "order/order.go", f"{order}.Service.Pay"),
            (f"{order}.Service.Pay", "order/order.go", f"{order}.Store.Save"),
            (f"{order}.Service.Pay", "order/order.go", f"{order}.check"),
        ])

    def test_other_calls_say_why_they_have_no_target(self):
        self.assertEqual(reasons(scan(SHOP)), [
            ("<expression>", "dynamic_call"), ("Abort", "missing_type_information"), ("Error", "standard_library_target"),
            # The web package was not loaded, so nobody confirmed that it has this function.
            ("Log", "external_target"), ("New", "standard_library_target"), ("Println", "standard_library_target"),
            ("done", "dynamic_call"),
        ])

    def test_call_site_position_is_the_called_name(self):
        site = next(entry for entry in scan(SHOP)["call_sites"]
                    if entry["name"] == "Pay" and entry["path"] == "handler/handler.go")
        self.assertEqual((site["line"], site["byte_column"], site["receiver"], site["argument_count"]),
                         (14, 22, "h.service", 1))

    def test_same_method_name_on_another_type_is_not_a_target(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype A struct{}\ntype B struct{}\n\nfunc (A) Run() {}\nfunc (B) Run() {}\n\n"
            "func use(b B) { b.Run() }\n")})
        self.assertEqual(calls(graph), [("m/a.use", "a/a.go", "m/a.B.Run")])

    def test_local_name_hides_a_package_function(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\nfunc run() {}\n\nfunc use(run func()) { run() }\n")})
        self.assertEqual((calls(graph), reasons(graph)), ([], [("run", "dynamic_call")]))

    def test_promoted_method_points_to_the_embedded_type(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Base struct{}\n\nfunc (*Base) Run() {}\n\ntype Child struct{ Base }\n\n"
            "func use(c *Child) { c.Run() }\n")})
        self.assertEqual(calls(graph), [("m/a.use", "a/a.go", "m/a.Base.Run")])

    def test_generic_function_and_method_resolve_to_their_declaration(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Box[T any] struct{ v T }\n\nfunc (b Box[T]) Get() T { return b.v }\n\n"
            "func Make[T any](v T) Box[T] { return Box[T]{v} }\n\n"
            "func use() int { return Make[int](1).Get() }\n")})
        self.assertEqual(calls(graph), [("m/a.use", "a/a.go", "m/a.Box.Get"), ("m/a.use", "a/a.go", "m/a.Make")])

    def test_package_initializer_belongs_to_its_variable(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\nfunc one() int { return 1 }\n\nvar x, y = one(), one()\n\nvar _ = one()\n")})
        self.assertEqual(calls(graph), [("a.go", "a/a.go", "m/a.one"), ("m/a.x", "a/a.go", "m/a.one"),
                                        ("m/a.y", "a/a.go", "m/a.one")])

    def test_syntax_error_is_reported_and_valid_calls_remain(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": "package a\n\nfunc one() {}\n\nfunc use() { one() }\n",
                      "a/bad.go": "package a\n\nfunc broken( {\n"})
        self.assertIn(("a/bad.go", "syntax_error"), diagnostics(graph))
        self.assertIn(("m/a.use", "a/a.go", "m/a.one"), calls(graph))

    def test_file_without_a_package_name_does_not_stop_the_scan(self):
        unfinished = {"empty": "", "comment": "// later\n", "name": "package\n", "keyword": "package func\n",
                      "clause": "func lost() {}\n", "blank": "\n\n",
                      "import": "package a\nimport `x\ny`\n",
                      "long": f'package a\nimport "{"x" * 5000}"\n'}
        graph = scan({"go.mod": "module m\n", "a/a.go": "package a\n\nfunc one() {}\n\nfunc use() { one() }\n",
                      **{f"a/{name}.go": body for name, body in unfinished.items()}})
        # The parser accepts any string as an import path, so those files have no syntax error.
        self.assertEqual(diagnostics(graph), sorted((f"a/{name}.go", "syntax_error") for name in unfinished
                                                    if name not in ("import", "long")))
        self.assertEqual(calls(graph), [("m/a.use", "a/a.go", "m/a.one")])

    def test_module_file_without_a_usable_path_does_not_stop_the_scan(self):
        for line in ('module ""', 'module "a\\tb"', "module a\u200bb", "module " + "x" * 5000):
            with self.subTest(line=line[:20]):
                graph = scan({"go.mod": "module m\n", "a/a.go": "package a\n\nfunc one() {}\n\nfunc use() { one() }\n",
                              "b/go.mod": line + "\n"})
                self.assertEqual(diagnostics(graph), [("b/go.mod", "module_context_missing")])
                self.assertEqual(calls(graph), [("m/a.use", "a/a.go", "m/a.one")])

    def test_file_with_many_syntax_errors_keeps_its_valid_parts(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\nfunc one() {}\n" + "var = 1\n" * 20 + "func use() { one() }\n")})
        self.assertEqual(diagnostics(graph), [("a/a.go", "syntax_error")])
        self.assertEqual(calls(graph), [("m/a.use", "a/a.go", "m/a.one")])

    def test_syntax_error_position_ignores_line_comments(self):
        # The later error is reported in a file whose name sorts first, so order must not follow the comment either.
        # The last file ends inside a function, which is the usual state of an unfinished edit.
        body = "package a\n//line z.go:900\nfunc broken( {\n//line a.go:1\nvar = 1\n"
        graph = scan({"go.mod": "module m\n", "a/a.go": "package a\n\nfunc one() {}\n\nfunc use() { one() }\n",
                      "a/bad.go": body, "a/wide.go": "package a\n/*line z.go:900:77*/ func broken( {\n",
                      "a/zero.go": "package a\n\nfunc open() {\n"})
        found = {entry["path"]: (entry["reason"], entry["line"]) for entry in graph["diagnostics"]}
        self.assertEqual(found, {"a/bad.go": ("syntax_error", 3), "a/wide.go": ("syntax_error", 2),
                                 "a/zero.go": ("syntax_error", 4)})
        self.assertIn(("m/a.use", "a/a.go", "m/a.one"), calls(graph))

    def test_import_alias_and_dot_import_resolve(self):
        graph = scan({"go.mod": "module m\n", "lib/lib.go": "package lib\n\nfunc Run() {}\n\nfunc Stop() {}\n",
                      "a/a.go": 'package a\n\nimport other "m/lib"\n\nfunc use() { other.Run() }\n',
                      "a/b.go": 'package a\n\nimport . "m/lib"\n\nfunc dot() { Stop() }\n'})
        self.assertEqual(calls(graph), [("m/a.dot", "lib/lib.go", "m/lib.Stop"), ("m/a.use", "lib/lib.go", "m/lib.Run")])

    def test_method_value_and_method_expression(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype T struct{}\n\nfunc (T) Run() {}\n\n"
            "func use(t T) {\n\tf := t.Run\n\tf()\n\tT.Run(t)\n}\n")})
        self.assertEqual((calls(graph), reasons(graph)), ([("m/a.use", "a/a.go", "m/a.T.Run")], [("f", "dynamic_call")]))

    def test_unnamed_interface_in_approved_code_is_not_external(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\nfunc use(x interface{ Run() }) { x.Run() }\n")})
        self.assertEqual(reasons(graph), [("Run", "dynamic_call")])

    def test_name_missing_from_an_approved_package_is_not_called_out_of_scope(self):
        graph = scan({"go.mod": "module m\n", "lib/lib.go": "package lib\n",
                      "a/a.go": 'package a\n\nimport "m/lib"\n\nfunc use() { lib.Gone() }\n'})
        self.assertEqual(reasons(graph), [("Gone", "missing_type_information")])

    def test_import_cycle_ends_and_keeps_local_calls(self):
        graph = scan({"go.mod": "module m\n",
                      "a/a.go": 'package a\n\nimport "m/b"\n\nfunc A() { local(); b.B() }\n\nfunc local() {}\n',
                      "b/b.go": 'package b\n\nimport "m/a"\n\nfunc B() { a.A() }\n'})
        self.assertIn(("m/a.A", "a/a.go", "m/a.local"), calls(graph))

    def test_position_ignores_line_comments_and_counts_bytes(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\r\n\r\nfunc một() {}\r\n\r\n//line other.go:900\r\nfunc use() { _ = \"ệ\"; một() }\r\n")})
        site = graph["call_sites"][0]
        self.assertEqual((site["path"], site["line"], site["byte_column"]), ("a/a.go", 6, 25))

    def test_method_in_another_file_keeps_its_type_in_the_name(self):
        graph = scan({"go.mod": "module m\n", "a/type.go": "package a\n\ntype T struct{}\n",
                      "a/run.go": "package a\n\nfunc (t *T) Run() {}\n"})
        self.assertIn(("method", "m/a.T.Run", "a/run.go"),
                      {(node["kind"], node.get("qualified_name"), node.get("path")) for node in graph["nodes"]})


@NEEDS_GO
class GoInterfaceTest(unittest.TestCase):
    def test_value_and_pointer_receivers_implement_with_the_same_signature_only(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Runner interface{ Run(n int) error }\n\n"
            "type Value struct{}\n\nfunc (Value) Run(n int) error { return nil }\n\n"
            "type Pointer struct{}\n\nfunc (*Pointer) Run(n int) error { return nil }\n\n"
            "type Func func()\n\nfunc (Func) Run(int) error { return nil }\n\n"
            "type Other struct{}\n\nfunc (Other) Run(n string) error { return nil }\n\n"
            "type Bare struct{}\n")})
        self.assertEqual(related(graph, "implements"), sorted(
            pair for name in ("Value", "Pointer", "Func")
            for pair in ((f"m/a.{name}", "m/a.Runner"), (f"m/a.{name}.Run", "m/a.Runner.Run"))))

    def test_type_method_and_interface_may_be_in_different_files(self):
        graph = scan({
            "go.mod": "module m\n",
            "port/port.go": "package port\n\ntype Store interface {\n\tSave(o Order) error\n}\n\ntype Order struct{}\n",
            "db/type.go": "package db\n\ntype Store struct{}\n",
            "db/save.go": 'package db\n\nimport "m/port"\n\nfunc (s *Store) Save(o port.Order) error { return nil }\n'})
        self.assertEqual(related(graph, "implements"),
                         [("m/db.Store", "m/port.Store"), ("m/db.Store.Save", "m/port.Store.Save")])
        # Each edge cites the line that shows it: the type for the type, the method for the method.
        self.assertEqual({(edge["path"], edge["line"]) for edge in graph["edges"] if edge["relation"] == "implements"},
                         {("db/type.go", 3), ("db/save.go", 5)})
        self.assertIn(("m/db.Store", "m/db.Store.Save"), related(graph, "method"))

    def test_embedded_type_supplies_the_method(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Job interface {\n\tRun()\n\tStop()\n}\n\n"
            "type Base struct{}\n\nfunc (*Base) Run() {}\n\n"
            "type Child struct{ Base }\n\nfunc (Child) Stop() {}\n")})
        self.assertEqual(related(graph, "implements"), [
            ("m/a.Base.Run", "m/a.Job.Run"), ("m/a.Child", "m/a.Job"), ("m/a.Child.Stop", "m/a.Job.Stop")])

    def test_embedded_interface_adds_its_methods(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            'package a\n\nimport "io"\n\ntype Reader interface{ Get() }\n\n'
            "type Store interface {\n\tReader\n\tio.Closer\n\tSave()\n}\n\n"
            "type Full struct{}\n\nfunc (Full) Get() {}\nfunc (Full) Save() {}\nfunc (Full) Close() error { return nil }\n\n"
            "type Half struct{}\n\nfunc (Half) Get() {}\nfunc (Half) Save() {}\n")})
        self.assertEqual(related(graph, "implements"), [
            ("m/a.Full", "m/a.Reader"), ("m/a.Full", "m/a.Store"), ("m/a.Full.Get", "m/a.Reader.Get"),
            ("m/a.Full.Save", "m/a.Store.Save"), ("m/a.Half", "m/a.Reader"), ("m/a.Half.Get", "m/a.Reader.Get")])

    def test_empty_interfaces_and_constraints_have_no_implementations(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Any interface{}\n\ntype Number interface{ ~int | ~string }\n\n"
            "type Both interface {\n\t~int\n\tRun()\n}\n\ntype ID int\n\nfunc (ID) Run() {}\n")})
        self.assertEqual((related(graph, "implements"), diagnostics(graph)), ([], []))

    def test_unexported_method_stays_inside_its_package(self):
        body = "type T struct{}\n\nfunc (T) run() {}\n"
        graph = scan({"go.mod": "module m\n", "b/b.go": f"package b\n\n{body}",
                      "a/a.go": f"package a\n\ntype Runner interface{{ run() }}\n\n{body}"})
        self.assertEqual(related(graph, "implements"), [("m/a.T", "m/a.Runner"), ("m/a.T.run", "m/a.Runner.run")])

    def test_missing_package_types_match_by_import_path_and_name(self):
        graph = scan({
            "go.mod": "module m\n",
            "port/port.go": ('package port\n\nimport "github.com/acme/web"\n\n'
                             "type Handler interface{ Handle(c web.Context) *web.Response }\n"),
            "same/same.go": ('package same\n\nimport x "github.com/acme/web"\n\n'
                             "type T struct{}\n\nfunc (T) Handle(c x.Context) *x.Response { return nil }\n"),
            "name/name.go": ('package name\n\nimport "github.com/acme/web"\n\n'
                             "type T struct{}\n\nfunc (T) Handle(c web.Session) *web.Response { return nil }\n"),
            "path/path.go": ('package path\n\nimport "github.com/other/web"\n\n'
                             "type T struct{}\n\nfunc (T) Handle(c web.Context) *web.Response { return nil }\n")})
        self.assertEqual(related(graph, "implements"),
                         [("m/same.T", "m/port.Handler"), ("m/same.T.Handle", "m/port.Handler.Handle")])
        self.assertEqual(diagnostics(graph), [])

    def test_naming_a_missing_type_does_not_hide_calls_that_use_it(self):
        # Without its source, nobody knows whether the type is a list, a map, a struct or a function.
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            'package a\n\nimport "github.com/acme/web"\n\ntype T struct{ filter web.List }\n\n'
            "func one() int { return 1 }\nfunc two() int { return 2 }\n\nfunc (t T) Find(f web.List) web.List {\n"
            '\t_ = web.List{{"a", one()}, {"b", web.List{"c", two()}}}\n\t_ = web.List{"d": one(), "e": two()}\n'
            "\tf.(T).Stop(t.filter[one()])\n\treturn web.List(two())\n}\n\nfunc (T) Stop(any) {}\n")})
        self.assertEqual([target for caller, _, target in calls(graph) if caller == "m/a.T.Find"],
                         ["m/a.T.Stop"] + ["m/a.one"] * 3 + ["m/a.two"] * 3)

    def test_damaged_interface_or_method_is_not_matched_on_its_valid_part(self):
        # Every intended interface also needs Load, or every intended method takes an argument, so T fits none of them.
        store = "package a\n\ntype Store interface {\n\tSave() error\n"
        saves = "package a\n\ntype T struct{}\n\nfunc (T) Save() error { return nil }\n"
        whole = {"a/store.go": store + "}\n", "a/t.go": saves}
        damaged = {
            "unfinished parameters": {"a/store.go": store + "\tLoad(\n}\n"},
            "unfinished name": {"a/store.go": store + "\tLo"},
            "end of file": {"a/store.go": store},
            "missing brace": {"a/store.go": store + "\nfunc other() {}\n"},
            "stray text": {"a/store.go": store + "\tLoad() = 3\n\tDrop() error\n}\n"},
            "missing name": {"a/store.go": store + "\t() error\n}\n"},
            "merge markers": {"a/store.go": store + "<<<<<<< HEAD\n\tLoad() error\n=======\n\tDrop() error\n>>>>>>> x\n}\n"},
            "many earlier errors": {"a/store.go": store.replace("\n", "\n" + "var = 1\n" * 20, 1) + "\tLoad(\n}\n"},
            "method parameters": {"a/t.go": saves.replace("Save()", "Save(x")},
            "method parameter type": {"a/t.go": saves.replace("Save()", "Save(x *)")},
            "method result": {"a/t.go": saves.replace("Save() error", "Save() (error,")},
            "embedded": {"a/store.go": store, "a/more.go": "package a\n\ntype More interface{ Store }\n"},
            "embedded alias": {"a/store.go": store.replace("Store interface", "Store = interface"),
                               "a/more.go": "package a\n\ntype More interface{ Store }\n"},
            "promoted method": {"a/t.go": saves.replace("struct{}", "struct{ Base }").replace("(T)", "(Base)").replace(
                "Save() error", "Save() (error,"), "a/base.go": "package a\n\ntype Base struct{}\n"},
            "struct": {"a/t.go": saves.replace("struct{}", "struct {\n\tSave(\n}")},
        }
        for label, files in damaged.items():
            with self.subTest(label):
                graph = scan({"go.mod": "module m\n", **whole, **files})
                self.assertEqual(related(graph, "implements"), [])
                self.assertLessEqual({"syntax_error", "implementation_context_missing"},
                                     {reason for _, reason in diagnostics(graph)})
        # An error in another declaration, or in the body of the method, says nothing about a complete signature.
        for path, body in (("a/store.go", store + "}\n\nfunc broken( {\n"),
                           ("a/t.go", saves.replace("return nil }\n", "\n\tif x := (\n"))):
            with self.subTest(path):
                graph = scan({"go.mod": "module m\n", **whole, path: body})
                self.assertEqual((related(graph, "implements"), diagnostics(graph)),
                                 ([("m/a.T", "m/a.Store"), ("m/a.T.Save", "m/a.Store.Save")], [(path, "syntax_error")]))

    def test_unknown_signature_is_reported_instead_of_matched(self):
        # A generic type of a missing package stays unknown, directly or behind a local alias.
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            'package a\n\nimport "github.com/acme/web"\n\ntype First = web.List[int]\n\ntype Second = web.Set[int]\n\n'
            "type Direct interface{ Put(v web.List[int]) }\n\ntype Aliased interface{ Add(v []First) }\n\n"
            "type T struct{}\n\nfunc (T) Put(v web.Set[int]) {}\nfunc (T) Add(v []Second) {}\n")})
        self.assertEqual(related(graph, "implements"), [])
        self.assertEqual(sorted((entry["reason"], entry["line"]) for entry in graph["diagnostics"]),
                         [("implementation_context_missing", line) for line in (9, 11, 13)])

    def test_unnamed_interface_around_a_missing_type_is_not_matched(self):
        # Two unnamed interfaces compare by their methods, and those of a missing type are unknown.
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            'package a\n\nimport "github.com/acme/web"\n\ntype Port interface{ Put(v interface{ web.Reader }) }\n\n'
            "type T struct{}\n\nfunc (T) Put(v interface{ web.Writer }) {}\n")})
        self.assertEqual((related(graph, "implements"), {entry["reason"] for entry in graph["diagnostics"]}),
                         ([], {"implementation_context_missing"}))

    def test_type_that_expands_forever_does_not_stop_the_scan(self):
        # Go rejects this source, but an approved file may still contain it.
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Runner interface{ Run() }\n\ntype Loop[T any] struct{ *Loop[*T] }\n\n"
            "type User struct{ Loop[int] }\n\ntype Plain struct{}\n\nfunc (Plain) Run() {}\n")})
        self.assertIn(("m/a.Plain", "m/a.Runner"), related(graph, "implements"))

    def test_missing_embedded_type_is_reported_instead_of_matched(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            'package a\n\nimport "github.com/acme/web"\n\ntype Runner interface{ Run() }\n\n'
            "type Wide interface {\n\tweb.Reader\n\tRun()\n}\n\n"
            "type Base struct{ *web.Model }\n\n"
            "type Child struct{ Base }\n\nfunc (Child) Run() {}\n\n"
            "type Plain struct{ model web.Model }\n\nfunc (Plain) Run() {}\n")})
        self.assertEqual(related(graph, "implements"), [("m/a.Plain", "m/a.Runner"), ("m/a.Plain.Run", "m/a.Runner.Run")])
        self.assertEqual(sorted((entry["reason"], entry["line"]) for entry in graph["diagnostics"]),
                         [("implementation_context_missing", line) for line in (7, 12, 14)])

    def test_generic_declarations_are_reported_but_their_instances_match(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Repo[T any] interface{ Get() T }\n\ntype Box[T any] struct{ v T }\n\n"
            "func (b Box[T]) Get() T { return b.v }\n\ntype Pair[T any] struct{ a, b T }\n\n"
            "type IntRepo interface{ Repo[int] }\n\ntype IntBox struct{ Box[int] }\n\ntype TextBox struct{ Box[string] }\n")})
        self.assertEqual(related(graph, "implements"), [("m/a.Box.Get", "m/a.Repo.Get"), ("m/a.IntBox", "m/a.IntRepo")])
        self.assertEqual(sorted((entry["reason"], entry["line"]) for entry in graph["diagnostics"]),
                         [("generic_implementation_unsupported", line) for line in (3, 5)])

    def test_an_interface_is_not_an_implementation(self):
        graph = scan({"go.mod": "module m\n", "a/a.go": (
            "package a\n\ntype Small interface{ Get() }\n\ntype Large interface {\n\tGet()\n\tSave()\n}\n\n"
            "type Alias = Small\n\ntype Wrapper struct{ Large }\n")})
        # The wrapper only forwards to whatever it holds, so the edge names that interface method.
        self.assertEqual(related(graph, "implements"), [
            ("m/a.Large.Get", "m/a.Small.Get"), ("m/a.Wrapper", "m/a.Large"), ("m/a.Wrapper", "m/a.Small")])

    def test_modules_and_packages_without_a_module_stay_apart(self):
        port = "package port\n\ntype Runner interface{ Run() }\n"
        impl = "package impl\n\ntype T struct{}\n\nfunc (T) Run() {}\n"
        for label, extra in {"two modules": {"left/go.mod": "module same\n", "right/go.mod": "module same\n"},
                             "no module": {}}.items():
            with self.subTest(label):
                graph = scan({**extra, "left/port/port.go": port, "right/impl/impl.go": impl})
                self.assertEqual(related(graph, "implements"), [])
        graph = scan({"a/port.go": port.replace("package port", "package a"),
                      "a/impl.go": impl.replace("package impl", "package a")})
        self.assertEqual(related(graph, "implements"), [("a.T", "a.Runner"), ("a.T.Run", "a.Runner.Run")])

    def test_test_types_reach_production_interfaces_but_not_the_reverse(self):
        graph = scan({
            "go.mod": "module m\n",
            "a/a.go": ("package a\n\ntype Order struct{}\n\ntype Store interface{ Save(o Order) }\n\n"
                       "type Real struct{}\n\nfunc (Real) Save(o Order) {}\nfunc (Real) Close() {}\n"),
            "a/a_test.go": ("package a\n\ntype closer interface{ Close() }\n\n"
                            "type inner struct{}\n\nfunc (inner) Save(o Order) {}\n\ntype wrapped struct{ Real }\n"),
            "a/x_test.go": ('package a_test\n\nimport "m/a"\n\ntype outer struct{}\n\n'
                            "func (outer) Save(o a.Order) {}\n")})
        self.assertEqual(related(graph, "implements"), [
            ("m/a.Real", "m/a.Store"), ("m/a.Real.Save", "m/a.Store.Save"),
            ("m/a.inner", "m/a.Store"), ("m/a.inner.Save", "m/a.Store.Save"),
            ("m/a.wrapped", "m/a.Store"), ("m/a.wrapped", "m/a.closer"),
            ("m/a_test.outer", "m/a.Store"), ("m/a_test.outer.Save", "m/a.Store.Save")])

    def test_walk_crosses_an_interface_to_its_implementation(self):
        files = {**SHOP, "db/db.go": ('package db\n\nimport "example.com/shop/order"\n\ntype Store struct{}\n\n'
                                      "func (s *Store) Save(o *order.Order) error { return nil }\n")}
        with repository(files) as root, tempfile.TemporaryDirectory() as folder:
            graphs = [Path(folder).resolve() / f"kb-{index}.json" for index in (1, 2)]
            for output in graphs:
                self.assertEqual(main([
                    "build", "--repo", str(root), "--allow", "go.mod", "--allow", "order", "--allow", "handler",
                    "--allow", "db", "--adapter", "go-types",
                    *(part for option in OPTIONS for part in ("--adapter-option", option)), "--output", str(output)]), 0)
            self.assertEqual(graphs[0].read_bytes(), graphs[1].read_bytes())
            names = {node["id"]: node.get("qualified_name")
                     for node in json.loads(graphs[0].read_text(encoding="utf-8"))["nodes"]}
            seed = next(key for key, name in names.items() if name == "example.com/shop/order.Store.Save")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                self.assertEqual(main(["walk", "--graph", str(graphs[0]), "--seed", seed, "--direction", "in",
                                       "--relation", "implements", "--depth", "1"]), 0)
        reached = {entry["node"]["qualified_name"] for entry in json.loads(printed.getvalue())["nodes"]}
        self.assertEqual(reached, {"example.com/shop/order.Store.Save", "example.com/shop/db.Store.Save"})


@NEEDS_GO
class GoRouteTest(unittest.TestCase):
    def test_route_joins_prefixes_and_points_to_its_handler(self):
        graph, routes = routed(
            'const base = "v1"\n\ntype set struct{ order *controllers.OrderController }\n\n'
            "func Api(c set) {\n"
            '\tfacades.Route().Get("/", controllers.Health)\n'
            "\tfacades.Route().Prefix(base).Middleware(guard()).Group(func(router route.Router) {\n"
            '\t\trouter.Get("/orders/{id}", (&controllers.OrderController{}).Show)\n'
            '\t\trouter.Prefix("/admin/").Prefix("orders").Group(func(inner route.Router) {\n'
            '\t\t\tinner.Middleware(guard()).\n\t\t\t\tPost("", c.order.Store).Name("store")\n'
            '\t\t\tinner.WithoutMiddleware(guard()).Any("list", c.order.Index)\n'
            '\t\t\trouter.Delete("/" + base, c.order.Store)\n'
            "\t\t})\n\t})\n}\n\nfunc guard() http.Middleware { return nil }\n")
        order = "controllers.OrderController"
        self.assertEqual(routes, [
            ("ANY /v1/admin/orders/list", f"{order}.Index", False), ("DELETE /v1/v1", f"{order}.Store", False),
            ("GET /", "controllers.Health", False), ("GET /v1/orders/{id}", f"{order}.Show", False),
            ("POST /v1/admin/orders", f"{order}.Store", False)])
        nodes = {node["id"]: node for node in graph["nodes"]}
        store = next(node for node in graph["nodes"] if node["name"] == "POST /v1/admin/orders")
        source = (ROUTE_IMPORTS).count("\n")
        self.assertEqual((store["kind"], store["path"], store["line"] - source), ("route", "routes/api.go", 11))
        site = next(site for site in graph["call_sites"] if nodes[site["caller"]] is store)
        self.assertEqual({key: site[key] for key in ("kind", "receiver", "name", "resolution")},
                         {"kind": "route_handler", "receiver": "c.order", "name": "Store", "resolution": "resolved"})
        self.assertEqual((site["line"] - source, site["byte_column"]), (11, '\t\t\t\tPost("", c.order.Store)'.index("Store") + 1))
        self.assertEqual(diagnostics(graph), [])

    def test_function_that_receives_the_router_gets_one_route_per_prefix(self):
        graph, routes = routed(
            "type admin struct{}\n\nfunc Api() {\n"
            '\tfacades.Route().Prefix("a").Group(func(r route.Router) { shared(r, true); admin{}.register(r) })\n'
            '\tfacades.Route().Prefix("b").Group(func(r route.Router) { shared(r, false) })\n'
            '\tfacades.Route().Prefix("c").Group(direct)\n'
            '\tcontrollers.Register(facades.Route().Prefix("d"), "/x")\n}\n\n'
            "func shared(router route.Router, all bool) {\n"
            '\trouter.Get("/one", controllers.Health)\n\tif !all {\n\t\treturn\n\t}\n'
            '\trouter.Get("/two", controllers.Health)\n}\n\n'
            'func (admin) register(router route.Router) { router.Get("/three", controllers.Health) }\n\n'
            'func direct(router route.Router) { router.Get("/four", controllers.Health) }\n',
            app__controllers__register=("package controllers\n\nimport \"github.com/goravel/framework/contracts/route\"\n\n"
                                        "func Register(router route.Router, path string) { router.Get(path+\"/five\", Health) }\n"))
        self.assertEqual(routes, [(f"GET {path}", "controllers.Health", False) for path in (
            "/a/one", "/a/three", "/a/two", "/b/one", "/c/four", "/d/x/five")])
        self.assertEqual(diagnostics(graph), [])

    def test_route_that_depends_on_a_condition_is_marked(self):
        _, routes = routed(
            'func Api(flags []string) {\n\tfacades.Route().Get("/always", controllers.Health)\n'
            '\tif len(flags) > 0 {\n\t\tfacades.Route().Get("/if", controllers.Health)\n\t} else {\n'
            '\t\tfacades.Route().Get("/else", controllers.Health)\n\t}\n'
            '\tfor range flags {\n\t\tfacades.Route().Get("/loop", controllers.Health)\n\t}\n'
            '\tswitch len(flags) {\n\tcase 1:\n\t\tfacades.Route().Get("/case", controllers.Health)\n\t}\n'
            '\tfacades.Route().Get("/before", controllers.Health)\n\tif len(flags) > 1 {\n\t\treturn\n\t}\n'
            '\tfacades.Route().Get("/after", controllers.Health)\n\tshared(facades.Route())\n}\n\n'
            'func shared(router route.Router) { router.Get("/shared", controllers.Health) }\n')
        self.assertEqual({name.split("/")[1]: conditional for name, _, conditional in routes},
                         {"always": False, "if": True, "else": True, "loop": True, "case": True, "before": False, "after": True,
                          "shared": True})

    def test_computed_route_is_reported_instead_of_guessed(self):
        body = (
            'type row struct{ path string }\n\nvar rows = []row{{"/x"}}\n\n'
            "func Api(name string, handler func(http.Context) http.Response) {\n"
            '\tfacades.Route().Get("/"+name, controllers.Health)\n'
            '\tfacades.Route().Get("/variable", handler)\n'
            '\tfacades.Route().Get("/wrapped", wrap(controllers.Health))\n'
            '\tfacades.Route().Prefix(name).Get("/prefix", controllers.Health)\n'
            "\tfacades.Route().Group(func(router route.Router) {\n\t\tfor _, r := range rows {\n"
            "\t\t\trouter.Get(r.path, controllers.Health)\n\t\t}\n\t})\n}\n\n"
            "func wrap(h http.HandlerFunc) http.HandlerFunc { return h }\n\n"
            'func nobodyCallsThis(router route.Router) { router.Get("/lost", controllers.Health) }\n\n'
            'type holder struct{ router route.Router }\n\nfunc (h holder) add() { h.router.Get("/held", controllers.Health) }\n')
        graph, routes = routed(body)
        self.assertEqual(routes, [])
        self.assertEqual({entry["reason"] for entry in graph["diagnostics"]}, {"dynamic_route"})
        source = (ROUTE_IMPORTS + body).split("\n")
        self.assertEqual([re.search(r"Get\((.*?)[,)]", source[entry["line"] - 1])[1] for entry in graph["diagnostics"]],
                         ['"/"+name', '"/variable"', '"/wrapped"', '"/prefix"', "r.path", '"/lost"', '"/held"'])

    def test_router_kept_in_a_variable_follows_its_assignments(self):
        graph, routes = routed(
            'func Api(flag bool) {\n\tapi := facades.Route().Prefix("v1")\n\tapi.Get("/a", controllers.Health)\n'
            '\tapi = api.Prefix("x").Middleware()\n\tapi.Get("/b", controllers.Health)\n'
            '\tvar other = facades.Route()\n\tother.Get("/c", controllers.Health)\n'
            '\tif flag {\n\t\tother = other.Prefix("y")\n\t}\n\tother.Get("/d", controllers.Health)\n}\n')
        self.assertEqual([name for name, *_ in routes], ["GET /c", "GET /v1/a", "GET /v1/x/b"])
        # The last route has one of two prefixes, so the map names neither.
        self.assertEqual(diagnostics(graph), [("routes/api.go", "dynamic_route")])

    def test_only_the_goravel_router_makes_routes(self):
        graph, routes = routed(
            "type cache struct{}\n\nfunc (cache) Get(key string, load func(http.Context) http.Response) {}\n"
            "func (cache) Prefix(key string) cache { return cache{} }\n\n"
            "type Router interface{ Post(path string, h http.HandlerFunc) }\n\n"
            'func Api(own Router, c cache) {\n\tc.Get("/x", controllers.Health)\n\tc.Prefix("a").Get("/y", controllers.Health)\n'
            '\town.Post("/z", controllers.Health)\n\tfacades.Config().Get("/w", controllers.Health)\n}\n',
            routes__other=('package routes\n\nimport (\n\t"m/app/controllers"\n\n\t"github.com/acme/facades"\n)\n\n'
                           'func Other() { facades.Route().Prefix("v1").Get("/x", controllers.Health) }\n'))
        self.assertEqual((routes, diagnostics(graph)), ([], []))

    def test_handler_without_a_declaration_keeps_its_route(self):
        graph, routes = routed(
            "func Api() {\n"
            '\tfacades.Route().Get("/inline", func(ctx http.Context) http.Response { return controllers.Health(ctx) })\n'
            '\tfacades.Route().Get("/library", http.Ping)\n'
            '\tfacades.Route().Get("/gone", controllers.Gone)\n}\n')
        self.assertEqual(routes, [("GET /gone", "missing_type_information", False), ("GET /inline", "inline_handler", False),
                                  ("GET /library", "external_target", False)])
        self.assertIn(("m/routes.Api", "app/controllers/order.go", "m/app/controllers.Health"), calls(graph))

    def test_resource_expands_to_the_methods_of_its_controller(self):
        _, routes = routed('func Api() { facades.Route().Prefix("v1").Resource("/orders", &controllers.OrderController{}) }\n')
        order = "controllers.OrderController"
        self.assertEqual(routes, [
            ("DELETE /v1/orders/{id}", "missing_type_information", False), ("GET /v1/orders", f"{order}.Index", False),
            ("GET /v1/orders/{id}", f"{order}.Show", False), ("PATCH /v1/orders/{id}", "missing_type_information", False),
            ("POST /v1/orders", f"{order}.Store", False), ("PUT /v1/orders/{id}", "missing_type_information", False)])

    def test_project_facade_is_the_same_router(self):
        # Newer Goravel projects keep their own facades package.
        graph = scan({"go.mod": "module m\n", "app/controllers/order.go": CONTROLLERS,
                      "app/facades/route.go": ('package facades\n\nimport "github.com/goravel/framework/contracts/route"\n\n'
                                               "func Route() route.Route { return nil }\n"),
                      "routes/api.go": ('package routes\n\nimport (\n\t"m/app/controllers"\n\t"m/app/facades"\n)\n\n'
                                        'func Api() { facades.Route().Get("/x", controllers.Health) }\n')})
        self.assertIn(("GET /x", "app/controllers/order.go", "m/app/controllers.Health"), calls(graph))

    def test_routes_in_test_files_are_not_endpoints(self):
        graph, routes = routed("", routes__api_test=(
            'package routes\n\nimport (\n\t"m/app/controllers"\n\n\t"github.com/goravel/framework/facades"\n)\n\n'
            'func setUp() { facades.Route().Get("/x", controllers.Health) }\n'))
        self.assertEqual((routes, diagnostics(graph)), ([], []))

    def test_function_with_a_syntax_error_makes_no_routes(self):
        # Without its closing brace, the first group would also take the routes that follow it.
        graph, routes = routed(
            'func Other() { facades.Route().Get("/y", controllers.Health) }\n\n'
            'func shared(r route.Router) { r.Get("/shared", controllers.Health) }\n\n'
            'func Api() {\n\tfacades.Route().Prefix("a").Group(func(r route.Router) {\n\t\tif true {\n'
            '\t\tr.Get("/x", controllers.Health)\n\t})\n\tfacades.Route().Prefix("b").Group(func(r route.Router) {\n'
            '\t\tshared(r)\n\t})\n}\n')
        self.assertEqual([name for name, *_ in routes], ["GET /y"])
        self.assertEqual({entry["reason"] for entry in graph["diagnostics"]}, {"syntax_error", "dynamic_route"})

    def test_function_that_calls_itself_ends(self):
        graph, routes = routed(
            'func Api() { nest(facades.Route()) }\n\n'
            'func nest(router route.Router) {\n\trouter.Get("/x", controllers.Health)\n\tnest(router.Prefix("a"))\n}\n')
        self.assertEqual(routes, [("GET /x", "controllers.Health", False)])

    def test_walk_goes_from_a_route_to_the_code_behind_an_interface(self):
        files = {**SHOP, "routes/api.go": (
            'package routes\n\nimport (\n\t"example.com/shop/handler"\n\n\t"github.com/goravel/framework/facades"\n)\n\n'
            'func Api() { facades.Route().Post("/orders/{id}/pay", (&handler.Handler{}).Pay) }\n'),
            "db/db.go": ('package db\n\nimport "example.com/shop/order"\n\ntype Store struct{}\n\n'
                         "func (s *Store) Save(o *order.Order) error { return nil }\n")}
        with repository(files) as root, tempfile.TemporaryDirectory() as folder:
            graph = Path(folder).resolve() / "kb.json"
            self.assertEqual(main(["build", "--repo", str(root), *(part for name in ("go.mod", "order", "handler", "db", "routes")
                                                                   for part in ("--allow", name)), "--adapter", "go-types",
                                   *(part for option in OPTIONS for part in ("--adapter-option", option)), "--output", str(graph)]), 0)
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                main(["find", "--graph", str(graph), "--text", "POST orders pay"])
            seed = json.loads(printed.getvalue())["matches"][0]["node"]
            self.assertEqual((seed["kind"], seed["name"]), ("route", "POST /orders/{id}/pay"))
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                main(["walk", "--graph", str(graph), "--seed", seed["id"], "--relation", "calls", "--depth", "3"])
        reached = [entry["node"]["qualified_name"] for entry in json.loads(printed.getvalue())["nodes"]]
        self.assertEqual(reached[:3], ["POST /orders/{id}/pay", "example.com/shop/handler.Handler.Pay",
                                       "example.com/shop/order.Service.Pay"])
        self.assertIn("example.com/shop/order.Store.Save", reached)


@NEEDS_GO
class GoModuleTest(unittest.TestCase):
    def test_two_modules_with_one_path_never_mix(self):
        lib = "package lib\n\nfunc Run() {}\n"
        use = 'package use\n\nimport "same/lib"\n\nfunc Use() { lib.Run() }\n'
        graph = scan({f"{side}/{name}": body for side in ("left", "right")
                      for name, body in {"go.mod": "module same\n", "lib/lib.go": lib, "use/use.go": use}.items()})
        nodes = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual({(edge["path"], nodes[edge["target"]]["path"]) for edge in graph["edges"]
                          if edge["relation"] == "calls"},
                         {("left/use/use.go", "left/lib/lib.go"), ("right/use/use.go", "right/lib/lib.go")})
        packages = [node for node in graph["nodes"] if node["kind"] == "namespace" and "same/lib" in node["name"]]
        self.assertEqual(len(packages), 2)

    def test_missing_go_mod_keeps_calls_inside_one_package(self):
        files = {name: body for name, body in SHOP.items() if name != "go.mod"}
        graph = scan(files)
        self.assertEqual({edge[2] for edge in calls(graph)}, {"order.Store.Save", "order.check"})
        self.assertEqual({entry for entry in diagnostics(graph)},
                         {(name, "module_context_missing") for name in files})

    def test_package_outside_the_scope_is_named_as_such(self):
        graph = scan(SHOP, allow=("go.mod", "handler"))
        self.assertEqual(calls(graph), [])
        self.assertIn(("NewService", "outside_scope"), reasons(graph))

    def test_nested_module_is_not_part_of_its_parent(self):
        graph = scan({"go.mod": "module m\n", "sub/go.mod": "module other\n", "sub/s.go": "package sub\n\nfunc S() {}\n",
                      "a/a.go": 'package a\n\nimport "m/sub"\n\nfunc use() { sub.S() }\n'})
        self.assertEqual((calls(graph), reasons(graph)), ([], [("S", "outside_scope")]))

    def test_other_mod_file_is_not_a_module(self):
        graph = scan({**SHOP, "music.mod": "not a module\n"})
        self.assertIn(("music.mod", "unsupported_module_file"), diagnostics(graph))

    def test_test_file_reaches_production_code_but_not_the_reverse(self):
        graph = scan({
            "go.mod": "module m\n",
            "a/a.go": "package a\n\nfunc Run() {}\n\nfunc use() { helper() }\n",
            "a/a_test.go": "package a\n\nfunc helper() { Run() }\n",
            "a/x_test.go": 'package a_test\n\nimport "m/a"\n\nfunc check() { a.Run() }\n',
        })
        self.assertEqual(calls(graph), [("m/a.helper", "a/a.go", "m/a.Run"), ("m/a_test.check", "a/a.go", "m/a.Run")])
        self.assertEqual(reasons(graph), [("helper", "missing_type_information")])

    def test_build_constraints_follow_the_stated_platform(self):
        files = {"go.mod": "module m\n", "a/a.go": "package a\n\nfunc use() { run() }\n",
                 "a/run_linux.go": "package a\n\nfunc run() {}\n",
                 "a/run_windows.go": "package a\n\nfunc run() {}\n",
                 "a/c.go": 'package a\n\nimport "C"\n\nfunc c() {}\n',
                 "a/tagged.go": "//go:build extra\n\npackage a\n\nfunc tagged() { run() }\n"}
        excluded = {name for name, reason in diagnostics(scan(files)) if reason == "excluded_by_build_constraint"}
        self.assertEqual(excluded, {"a/run_windows.go", "a/c.go", "a/tagged.go"})
        graph = scan(files, options=["goos=windows", "tags=extra"])
        self.assertEqual(calls(graph), [("m/a.tagged", "a/run_windows.go", "m/a.run"),
                                        ("m/a.use", "a/run_windows.go", "m/a.run")])


@NEEDS_GO
class GoBuildTest(unittest.TestCase):
    def test_build_and_query_commands_accept_go(self):
        with repository(SHOP) as root, tempfile.TemporaryDirectory() as folder:
            graphs = [Path(folder).resolve() / f"kb-{index}.json" for index in (1, 2)]
            for output in graphs:
                code = main(["build", "--repo", str(root), "--allow", "go.mod", "--allow", "order", "--allow", "handler",
                             "--adapter", "go-types", *(part for option in OPTIONS for part in ("--adapter-option", option)),
                             "--output", str(output)])
                self.assertEqual(code, 0)
            self.assertEqual(graphs[0].read_bytes(), graphs[1].read_bytes())
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                main(["query", "--graph", str(graphs[0]), "--symbol", "example.com/shop/order.Service.Pay",
                      "--direction", "in", "--relation", "calls"])
        callers = [row["neighbor"]["qualified_name"] for row in json.loads(printed.getvalue())["matches"][0]["incoming"]]
        self.assertEqual(callers, ["example.com/shop/handler.Handler.Pay"])

    def test_identity_records_the_platform(self):
        def identity(*options):
            return scan(SHOP, options=options)["provenance"]["context"]["adapters"][0]["identity"]

        self.assertRegex(identity(), r"\A[0-9a-f]{64}\Z")
        self.assertEqual(identity(), identity("goos=linux", "goarch=amd64"))
        self.assertNotEqual(identity(), identity("goos=windows"))


class GoSafetyTest(unittest.TestCase):
    def test_go_without_the_adapter_stays_unsupported(self):
        with repository(SHOP) as root:
            graph = build_graph(root, allow=("go.mod", "order"))
        self.assertEqual({entry["reason"] for entry in graph["skipped"]}, {"unsupported_language"})

    def test_profile_requires_trusted_paths(self):
        for options in ([], ["helper=/trusted/helper"], ["helper=relative", "goroot=/trusted/go"],
                        ["helper=/trusted/helper", "goroot=/trusted/go", "extra=1"]):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "go-types"):
                catalog.load_batch_profiles("go-types", options)

    def test_paths_inside_the_repository_are_refused(self):
        with repository(SHOP) as root:
            for options in ([f"helper={root / 'helper'}", "goroot=/trusted/go"],
                            ["helper=/trusted/helper", f"goroot={root / 'go'}"]):
                with self.subTest(options=options), self.assertRaisesRegex(ValueError, "outside the inspected repository"):
                    catalog.load_batch_profiles("go-types", options, repo_root=root)

    def _scan_with_script(self, body):
        """Run a stand-in helper, so the transport is tested without a Go installation."""
        with repository({"a.go": "package a\n\nfunc a() {}\n"}) as root, tempfile.TemporaryDirectory() as folder:
            tools = Path(folder).resolve()
            helper = tools / "helper"
            helper.write_text(f"#!{sys.executable}\nimport json, os, sys, time\n{body}\n", encoding="utf-8")
            helper.chmod(0o700)
            (tools / "go/src").mkdir(parents=True)
            (tools / "go/VERSION").write_text("go1.26\n", encoding="utf-8")
            adapters = catalog.load_batch_profiles("go-types", [f"helper={helper}", f"goroot={tools / 'go'}"], repo_root=root)
            return build_graph(root, allow=("a.go",), batch_adapters=adapters)

    @unittest.skipIf(sys.platform == "win32", "The stand-in helper is a POSIX script")
    def test_invalid_helper_output_writes_no_graph(self):
        row = {"declarations": [["function", "a", "a.a", 3]], "members": [], "imports": [], "packages": [],
               "sites": [], "relations": [], "routes": [], "requests": [], "diagnostics": []}
        broken = {
            "not JSON": "print('nope')",
            "failure": "sys.exit(3)",
            "missing file": "print(json.dumps({}))",
            "unknown kind": f"print(json.dumps({{'a.go': {dict(row, declarations=[['widget', 'a', 'a.a', 3]])!r}}}))",
            "line outside the file": f"print(json.dumps({{'a.go': {dict(row, declarations=[['function', 'a', 'a.a', 99]])!r}}}))",
            "target outside the scope": "print(json.dumps({'a.go': "
                                        f"{dict(row, sites=[[0, None, 'b', 3, 1, 0, ['b.go', 0], None]])!r}}}))",
            "relation outside the scope": "print(json.dumps({'a.go': "
                                          f"{dict(row, relations=[['implements', ['a.go', 0], ['b.go', 0], 3]])!r}}}))",
            "unknown relation": "print(json.dumps({'a.go': "
                                f"{dict(row, relations=[['resembles', ['a.go', 0], ['a.go', 0], 3]])!r}}}))",
            "function that implements": "print(json.dumps({'a.go': "
                                        f"{dict(row, relations=[['implements', ['a.go', 0], ['a.go', 0], 3]])!r}}}))",
            "route without a method": "print(json.dumps({'a.go': "
                                      f"{dict(row, routes=[['/x', 3, None, 'a', 3, 1, ['a.go', 0], None, False]])!r}}}))",
            "route handler outside the scope": "print(json.dumps({'a.go': "
                                               f"{dict(row, routes=[['GET /x', 3, None, 'b', 3, 1, ['b.go', 0], None, False]])!r}}}))",
            "unknown reason": "print(json.dumps({'a.go': "
                              f"{dict(row, sites=[[0, None, 'b', 3, 1, 0, None, 'because']])!r}}}))",
        }
        for label, body in broken.items():
            with self.subTest(label), self.assertRaisesRegex(ValueError, "Go helper"):
                self._scan_with_script(body)
        self.assertEqual(len(self._scan_with_script(f"print(json.dumps({{'a.go': {row!r}}}))")["nodes"]), 2)

    @unittest.skipIf(sys.platform == "win32", "The stand-in helper is a POSIX script")
    def test_helper_gets_a_closed_environment(self):
        body = ("allowed = {'GOROOT', 'GOOS', 'GOARCH', 'CGO_ENABLED', 'GO111MODULE', 'GOTOOLCHAIN', 'GOPROXY',\n"
                "           'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LC_CTYPE', '__CF_USER_TEXT_ENCODING'}\n"
                "row = {'declarations': [], 'members': [], 'imports': [], 'packages': [], 'sites': [], 'relations': [],\n"
                "       'routes': [], 'requests': [], 'diagnostics': []}\n"
                "print(json.dumps({'a.go': row}) if set(os.environ) <= allowed else 'leak')")
        with mock.patch.dict(os.environ, {"GOFLAGS": "-toolexec=evil", "GOPATH": "/evil"}):
            self.assertEqual(len(self._scan_with_script(body)["nodes"]), 1)

    @unittest.skipIf(sys.platform == "win32", "The stand-in helper is a POSIX script")
    def test_slow_helper_is_stopped(self):
        with mock.patch("tools.source_map.adapters.golang.adapter._TIMEOUT_SECONDS", 0.5), \
                self.assertRaisesRegex(ValueError, "Go helper"):
            self._scan_with_script("time.sleep(30)")


if __name__ == "__main__":
    unittest.main()
