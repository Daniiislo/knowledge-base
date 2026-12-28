"""Check routes and requests of .NET code from the source text to the map, with a real compiler."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest

from roslyn_test_support import has_roslyn, roslyn_adapters
from tools.source_map.link import link_maps
from tools.source_map.pipeline.build import build_graph

_REFERENCES = Path(os.environ.get("KB_TEST_ROSLYN_REFERENCES") or "missing")
_USINGS = ("using System;\nusing System.Net.Http;\nusing System.Net.Http.Json;\nusing System.Threading.Tasks;\n"
           "using Microsoft.AspNetCore.Builder;\nusing Microsoft.AspNetCore.Http;\nusing Microsoft.AspNetCore.Mvc;\n"
           "using Microsoft.AspNetCore.Routing;\nusing Microsoft.Extensions.Configuration;\n"
           "using Microsoft.Extensions.DependencyInjection;\n#line 1\n")


@unittest.skipUnless(has_roslyn() and (_REFERENCES / "Microsoft.AspNetCore.Routing.dll").is_file(),
                     "Requires a trusted Roslyn helper and the references of ASP.NET Core")
class DotnetWebTest(unittest.TestCase):
    def scan(self, files, *, usings=_USINGS):
        """Map a few files. The usings stand in the first lines, so the line numbers of a test count after them."""
        self.before = usings.count("\n") if usings else 0
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name, body in (files if isinstance(files, dict) else {"app.cs": files}).items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(usings.replace("#line 1\n", "\n") + textwrap.dedent(body), encoding="utf-8")
        subprocess.run(["git", "-C", folder.name, "init", "-q"], check=True)
        subprocess.run(["git", "-C", folder.name, "add", "."], check=True, capture_output=True)
        self.graph = build_graph(root, allow=tuple(sorted({path.name for path in root.iterdir() if path.name != ".git"})), batch_adapters=roslyn_adapters())
        self.nodes = {node["id"]: node for node in self.graph["nodes"]}
        return self.graph

    def routes(self, files, **options):
        """Return each route as (name, line, handler or the reason why it is open)."""
        self.scan(files, **options)
        sites = {site["caller"]: site for site in self.graph["call_sites"] if site.get("kind") == "route_handler"}
        targets = {edge["source"]: self.nodes[edge["target"]] for edge in self.graph["edges"] if edge["source"] in sites}
        result = []
        for node in self.graph["nodes"]:
            if node["kind"] == "route":
                target = targets.get(node["id"])
                result.append((node["name"], node["line"] - self.before,
                               f"{target['name']}:{target['line'] - self.before}" if target else sites[node["id"]]["reason"]))
        return result

    def names(self, files, **options):
        return [name for name, _, _ in self.routes(files, **options)]

    def open_lines(self):
        return [entry["line"] - self.before for entry in self.graph["diagnostics"] if entry["reason"] == "dynamic_route"]


class MinimalApiTest(DotnetWebTest):
    def test_each_registration_becomes_a_route_with_its_handler(self):
        self.assertEqual(self.routes("""\
            var app = WebApplication.Create();
            const string Items = "/items";
            app.MapGet(Items, Handlers.All);
            app.MapPost("items/", Handlers.Add);
            app.MapPut(Items + "/{id:int}", () => "x");
            app.MapDelete($"{Items}/{{id:int:min(1)?}}", Local);
            app.MapPatch("/items/{name=box}/{*rest}", Handlers.Add);
            app.MapMethods("/check", new[] { HttpMethods.Options, "head" }, Handlers.Add);
            app.Map("/any", Handlers.Add);
            app.Run();
            static string Local() => "";
            static class Handlers {
                public static string All() => "";
                public static string Add() => "";
            }
            """), [
            ("GET /items", 3, "All:13"), ("POST /items", 4, "Add:14"), ("PUT /items/{id}", 5, "<anonymous>:5"),
            ("DELETE /items/{id?}", 6, "Local:11"), ("PATCH /items/{name?}/{*rest}", 7, "Add:14"),
            ("OPTIONS /check", 8, "Add:14"), ("HEAD /check", 8, "Add:14"), ("ANY /any", 9, "Add:14")])
        routes = {node["name"]: node for node in self.graph["nodes"] if node["kind"] == "route"}
        self.assertEqual(routes["PUT /items/{id}"]["accepts"], {"id": "integer"})
        self.assertEqual(routes["DELETE /items/{id?}"]["accepts"], {"id": "other"})
        self.assertNotIn("accepts", routes["GET /items"])
        self.assertEqual({node["ignore_case"] for node in routes.values()}, {True})
        self.assertEqual(self.open_lines(), [])

    def test_prefix_follows_groups_and_functions(self):
        self.assertEqual(self.names("""\
            var app = WebApplication.Create();
            var api = app.MapGroup("/api").RequireAuthorization();
            api.MapGroup("orders").MapGet("/", () => "");
            Orders.Map(api.MapGroup("a"));
            Orders.Map(app);
            app.MapVersion("v1").MapGet("/x", () => "");
            app.UseRouting().UseEndpoints(all => { all.MapGet("/inner", () => ""); });
            static class Orders {
                public static void Map(IEndpointRouteBuilder routes) => Deep(routes.MapGroup("deep"), "/end");
                static void Deep(IEndpointRouteBuilder routes, string last) { routes.MapGet(last, () => ""); }
                public static RouteGroupBuilder MapVersion(this WebApplication app, string version) {
                    var group = app.MapGroup(version);
                    group.MapGet("/own", () => "");
                    return group;
                }
            }
            """), ["GET /api/orders", "GET /v1/x", "GET /inner", "GET /api/a/deep/end", "GET /deep/end", "GET /v1/own"])
        self.assertEqual(self.open_lines(), [])

    def test_a_prefix_or_path_that_is_not_settled_is_reported(self):
        self.assertEqual(self.routes("""\
            var app = WebApplication.Create();
            app.MapGet(Environment.MachineName, () => "");
            app.MapGet("/a/" + args[0], () => "");
            app.MapMethods("/b", args, () => "");
            Delegate held = () => "";
            app.MapGet("/c", held);
            static class Plugin {
                public static void Map(IEndpointRouteBuilder routes) { routes.MapGet("/plugin", () => ""); }
                static void Twice(WebApplication app) {
                    var group = app.MapGroup("/one");
                    group = app.MapGroup("/two");
                    group.MapGet("/x", () => "");
                }
            }
            """), [("GET /c", 6, "dynamic_call")])
        self.assertEqual(self.open_lines(), [2, 3, 4, 8, 12])

    def test_only_the_library_registers_routes(self):
        self.assertEqual(self.names("""\
            var own = new Own();
            own.MapGet("/x", () => "");
            class Own { public void MapGet(string path, Func<string> run) { } }
            """), [])
        self.assertEqual(self.open_lines(), [])

    def test_conditions_are_marked(self):
        self.scan("""\
            var app = WebApplication.Create();
            app.MapGet("/always", () => "");
            if (app.Environment.IsProduction()) app.MapGet("/if", () => "");
            foreach (var one in args) app.MapGet("/loop", () => "");
            if (args.Length > 0) Part.Map(app);
            if (args.Length > 3) return;
            app.MapGet("/late", () => "");
            static class Part { public static void Map(IEndpointRouteBuilder app) { app.MapGet("/part", () => ""); } }
            """)
        marked = {self.nodes[site["caller"]]["name"]: bool(site.get("conditional")) for site in self.graph["call_sites"]
                  if site.get("kind") == "route_handler"}
        self.assertEqual(marked, {"GET /always": False, "GET /if": True, "GET /loop": True, "GET /late": True, "GET /part": True})

    def test_a_function_with_a_syntax_error_makes_no_route(self):
        self.assertEqual(self.names("""\
            static class Good { static void Map(WebApplication app) { app.MapGet("/good", () => ""); } }
            static class Bad { static void Map(WebApplication app) { app.MapGet("/bad", () => ""; } }
            """), ["GET /good"])
        self.assertEqual(self.open_lines(), [2])

    def test_tests_register_no_routes(self):
        self.assertEqual(self.names({"app.cs": 'static class A { static void Map(WebApplication app) { app.MapGet("/a", () => ""); } }',
                                     "tests/b.cs": "namespace Xunit { class FactAttribute : Attribute { } }\n"
                                                   "class B { [Xunit.Fact] void Run() { WebApplication.Create().MapGet(\"/b\", () => \"\"); } }"}),
                         ["GET /a"])


class ControllerTest(DotnetWebTest):
    def test_override_inherits_nonaction_and_routes_through_other_attributes(self):
        self.assertEqual(self.names('''
            public abstract class BaseController : ControllerBase {
                [NonAction] public virtual string Hidden() => "";
                [HttpGet("/items")] public virtual string Items() => "";
            }
            public class ShopController : BaseController {
                [HttpGet("/hidden")] public override string Hidden() => "";
                [Produces("application/json")] public override string Items() => "";
            }
            '''), ["GET /items"])

    def test_attributes_of_the_controller_and_the_action_are_joined(self):
        self.assertEqual(self.routes("""\
            [ApiController, Route("api/[controller]")]
            public class OrdersController : ControllerBase {
                [HttpGet] public string All() => "";
                [HttpGet("{id:guid}")] public string One(Guid id) => "";
                [HttpPost("[action]")] public string DraftAsync() => "";
                [HttpPut("/direct/{id}"), HttpPatch("~/tilde")] public string Direct() => "";
                [HttpDelete, Route("gone"), Route("removed")] public string Remove() => "";
                [AcceptVerbs("GET", "post", Route = "verbs")] public string Verbs() => "";
                [Route("any"), ActionName("Named")] public string Any() => "";
                [HttpGet("named/[action]"), ActionName("Named")] public string Other() => "";
                [NonAction] public string Hidden() => "";
                public static string Static() => "";
                [HttpGet("private")] string Private() => "";
                public override string ToString() => "";
            }
            class HiddenController : ControllerBase { [HttpGet("/hidden")] public string All() => ""; }
            """), [
            ("GET /api/Orders", 3, "All:3"), ("GET /api/Orders/{id}", 4, "One:4"), ("POST /api/Orders/Draft", 5, "DraftAsync:5"),
            ("PUT /direct/{id}", 6, "Direct:6"), ("PATCH /tilde", 6, "Direct:6"),
            ("DELETE /api/Orders/gone", 7, "Remove:7"), ("DELETE /api/Orders/removed", 7, "Remove:7"),
            ("GET /api/Orders/verbs", 8, "Verbs:8"), ("POST /api/Orders/verbs", 8, "Verbs:8"),
            ("ANY /api/Orders/any", 9, "Any:9"), ("GET /api/Orders/named/Named", 10, "Other:10")])
        self.assertEqual(self.open_lines(), [])

    def test_inherited_routes_and_actions_belong_to_each_controller(self):
        self.assertEqual(self.routes("""\
            [Route("v{version:apiVersion}/[controller]"), Route("[controller]")]
            public abstract class Base : ControllerBase {
                [HttpGet("ping")] public string Ping() => "";
                [HttpGet("over")] public virtual string Over() => "";
            }
            public class OneController : Base { public override string Over() => ""; }
            [Area("Shop"), Route("[area]/two")]
            public class TwoController : Base { [HttpGet("[[x]]")] public string Own() => ""; }
            """), [
            ("GET /v{version}/One/ping", 3, "Ping:3"), ("GET /One/ping", 3, "Ping:3"), ("GET /Shop/two/ping", 3, "Ping:3"),
            ("GET /Shop/two/over", 4, "Over:4"), ("GET /v{version}/One/over", 6, "Over:6"), ("GET /One/over", 6, "Over:6"),
            ("GET /Shop/two/[x]", 8, "Own:8")])

    def test_a_route_that_code_decides_is_reported(self):
        self.assertEqual(self.names("""\
            public class ApiRouteAttribute : RouteAttribute { public ApiRouteAttribute(string end) : base("api/" + end) { } }
            [ApiRoute("x")]
            public class AController : ControllerBase { [HttpGet("a")] public string A() => ""; }
            public class BController : ControllerBase { [HttpGet("b")] public string B() => ""; }
            """), ["GET /b"])
        self.assertEqual(self.open_lines(), [3])
        self.assertEqual(self.names("""\
            class Slug : IOutboundParameterTransformer { public string? TransformOutbound(object? value) => ""; }
            [Route("api/[controller]")] public class AController : ControllerBase {
                [HttpGet] public string A() => "";
                [HttpGet("/fixed")] public string B() => "";
            }
            """), ["GET /fixed"])
        self.assertEqual(self.open_lines(), [3])

    def test_a_group_around_the_controllers_adds_its_prefix(self):
        self.assertEqual(self.names("""\
            var app = WebApplication.Create();
            app.MapGroup("/base").MapControllers();
            [Route("a")] public class AController : ControllerBase { [HttpGet] public string A() => ""; }
            """), ["GET /base/a"])


class DefaultRouteTest(DotnetWebTest):
    def test_conventional_controller_routes_keep_their_group_prefix(self):
        self.assertEqual(self.names('''
            var app = WebApplication.Create();
            app.MapGroup("/api").MapControllerRoute("default", "{controller}/{action}");
            public class HomeController : ControllerBase { public string Index() => ""; }
            '''), ["ANY /api/Home/Index"])

    def test_pattern_gives_each_action_its_addresses(self):
        self.assertEqual(self.routes("""\
            var app = WebApplication.Create();
            app.MapControllerRoute("blog", "blog/{*article}", new { controller = "Blog", action = "Article" });
            app.MapControllerRoute(name: "areas", pattern: "{area:exists}/{controller=Home}/{action=Index}/{id?}");
            app.MapDefaultControllerRoute();
            public class HomeController : Controller {
                public string Index() => "";
                [HttpPost] public string Send() => "";
                [Route("own")] public string Own() => "";
            }
            public class BlogController : Controller { public string Article() => ""; }
            [Area("Admin")] public class UsersController : Controller { public string Index() => ""; }
            """), [
            ("ANY /Home/Index/{id?}", 6, "Index:6"), ("ANY /Home", 6, "Index:6"), ("ANY /", 6, "Index:6"),
            ("POST /Home/Send/{id?}", 7, "Send:7"), ("ANY /own", 8, "Own:8"),
            ("ANY /blog/{*article}", 10, "Article:10"), ("ANY /Blog/Article/{id?}", 10, "Article:10"),
            ("ANY /Admin/Users/Index/{id?}", 11, "Index:11"), ("ANY /Admin/Users", 11, "Index:11")])
        self.assertEqual(self.open_lines(), [])

    def test_a_controller_without_any_address_is_reported(self):
        self.assertEqual(self.names("public class LostController : Controller { public string Index() => \"\"; }"), [])
        self.assertEqual(self.open_lines(), [1])

    def test_web_api_of_the_old_framework_without_its_packages(self):
        self.assertEqual(self.routes("""\
            using System.Web.Http;
            public static class WebApiConfig {
                public static void Register(HttpConfiguration config) {
                    config.MapHttpAttributeRoutes();
                    config.Routes.MapHttpRoute(name: "DefaultApi", routeTemplate: "api/{controller}/{id}",
                        defaults: new { id = RouteParameter.Optional });
                }
            }
            public class ProductsController : ApiController {
                public string GetAll() => "";
                public string Get(int id) => "";
                public string PostProduct(string body) => "";
                [HttpDelete] public string Remove(int id) => "";
                [HttpGet, Route("~/api/special")] public string Special() => "";
                public string Other() => "";
            }
            [RoutePrefix("api/books")] public class BooksController : ApiController {
                [Route("")] public string Get() => "";
                [Route("{id:int}")] public string GetOne(int id) => "";
                [Route("{id:int}/lend"), HttpPost] public string Lend(int id) => "";
            }
            """, usings=""), [
            ("GET /api/Products", 10, "GetAll:10"), ("GET /api/Products/{id}", 11, "Get:11"), ("POST /api/Products", 12, "PostProduct:12"),
            ("DELETE /api/Products/{id}", 13, "Remove:13"), ("GET /api/special", 14, "Special:14"), ("POST /api/Products", 15, "Other:15"),
            ("GET /api/books", 18, "Get:18"), ("GET /api/books/{id}", 19, "GetOne:19"), ("POST /api/books/{id}/lend", 20, "Lend:20")])
        self.assertEqual(self.open_lines(), [])

    def test_mvc_of_the_old_framework_without_its_packages(self):
        self.assertEqual(self.routes({"Config.cs": """\
            using System.Web.Mvc;
            using System.Web.Routing;
            public class RouteConfig {
                public static void RegisterRoutes(RouteCollection routes) {
                    routes.IgnoreRoute("{resource}.axd/{*pathInfo}");
                    routes.MapMvcAttributeRoutes();
                    routes.MapRoute("Default", "{controller}/{action}/{id}",
                        new { controller = "Home", action = "Index", id = UrlParameter.Optional });
                }
            }
            public class HomeController : Controller {
                public ActionResult Index() => null;
                [HttpPost, ActionName("Send")] public ActionResult SendPost() => null;
                [Route("about/us")] public ActionResult About() => null;
            }
            """, "Areas/Admin/All.cs": """\
            using System.Web.Mvc;
            namespace Shop.Areas.Admin {
                public class AdminAreaRegistration : AreaRegistration {
                    public override string AreaName => "Admin";
                    public override void RegisterArea(AreaRegistrationContext context) {
                        context.MapRoute("Admin_default", "Admin/{controller}/{action}/{id}", new { action = "Index", id = UrlParameter.Optional });
                    }
                }
            }
            namespace Shop.Areas.Admin.Controllers {
                public class UsersController : Controller { public ActionResult Index() => null; }
            }
            """}, usings=""), [
            ("ANY /Admin/Users/Index/{id?}", 11, "Index:11"), ("ANY /Admin/Users", 11, "Index:11"),
            ("ANY /Home/Index/{id?}", 12, "Index:12"), ("ANY /Home", 12, "Index:12"), ("ANY /", 12, "Index:12"),
            ("POST /Home/Send/{id?}", 13, "SendPost:13"), ("ANY /about/us", 14, "About:14")])

    def test_a_missing_library_counts_only_with_its_import(self):
        self.assertEqual(self.names("""\
            public class ProductsController : ApiController { [Route("a")] public string Get() => ""; }
            """, usings=""), [])
        self.assertEqual(self.names("""\
            using System.Web.Http;
            namespace Own { public class ApiController { } }
            namespace Own { public class ProductsController : ApiController { [Route("a")] public string Get() => ""; } }
            """, usings=""), [])


class RequestTest(DotnetWebTest):
    def test_prepared_message_mutations_do_not_settle_a_false_destination(self):
        self.assertEqual(self.requests('''
            class Api(HttpClient http) {
                Task Late() {
                    var message = new HttpRequestMessage(HttpMethod.Get, "http://shop/actual");
                    var sent = http.SendAsync(message);
                    message.RequestUri = new Uri("http://shop/never-sent");
                    return sent;
                }
                Task Choice(bool other) {
                    var message = new HttpRequestMessage(HttpMethod.Get, "http://shop/a");
                    if (other) message.RequestUri = new Uri("http://shop/b");
                    return http.SendAsync(message);
                }
            }
            '''), [("Late", "GET", None, None), ("Choice", "GET", None, None)])

    def requests(self, files, **options):
        """Return each request as (sender, method, base, address), in the order of the source."""
        self.scan(files, **options)
        calls = sorted(self.graph["http_calls"], key=lambda call: (call["path"], call["line"], call["byte_column"]))
        return [(self.nodes[call["caller"]]["name"], call["method"], call["base"], call["address"]) for call in calls]

    def test_each_method_of_the_client_is_read(self):
        self.assertEqual(self.requests("""\
            class Api(HttpClient http) {
                const string Host = "https://user:secret@Shop.test:8080";
                async Task Run(int id, object body) {
                    await http.GetAsync(Host + "/a?x=1");
                    await http.GetStringAsync($"{Host}/a/{id}#top");
                    await http.PostAsync(Host + "/b", null);
                    await http.PutAsJsonAsync(new Uri(Host + "/c"), body);
                    await http.DeleteAsync(string.Format("{0}/d/{1}/{{x}}", Host, id));
                    await http.PatchAsync(new Uri(new Uri(Host + "/v1/"), "e"), null);
                    var found = await http.GetFromJsonAsync<Missing>(requestUri: Host + "/f");
                    await http.DeleteFromJsonAsync<int>(Host + "/g/" + Uri.EscapeDataString("a b"));
                }
            }
            """), [("Run", method, "https://shop.test:8080", address) for method, address in (
                ("GET", "/a"), ("GET", "/a/{}"), ("POST", "/b"), ("PUT", "/c"), ("DELETE", "/d/{}/{x}"), ("PATCH", "/v1/e"), ("GET", "/f"),
                ("DELETE", "/g/a%20b"))])

    def test_a_prepared_message_is_one_request(self):
        self.assertEqual(self.requests("""\
            class Api {
                static readonly HttpClient Http = new() { BaseAddress = new Uri("http://shop/base/") };
                Task First() => Http.SendAsync(new HttpRequestMessage(HttpMethod.Post, "a"));
                Task Second() { var message = new HttpRequestMessage { Method = new HttpMethod("patch"), RequestUri = new Uri("/b", UriKind.Relative) }; return Http.SendAsync(message); }
                Task Third() { var message = new HttpRequestMessage(); message.RequestUri = new Uri("c/", UriKind.Relative); return Http.SendAsync(message); }
                Task Fourth(string path) => Http.SendAsync(Make(HttpMethod.Delete, path + "/d"));
                static HttpRequestMessage Make(HttpMethod method, string path) => new HttpRequestMessage(method, "x/" + path);
            }
            """), [("First", "POST", "http://shop", "/base/a"), ("Second", "PATCH", "http://shop", "/b"), ("Third", "GET", "http://shop", "/base/c/"),
                   ("Fourth", "DELETE", "http://shop", "/base/x/{}/d")])

    def test_the_registration_of_a_client_names_the_server(self):
        self.assertEqual(self.requests("""\
            var builder = WebApplication.CreateBuilder();
            builder.Services.AddHttpClient<Typed>(client => client.BaseAddress = new Uri("https+http://catalog-api"));
            builder.Services.AddHttpClient<IFaced, Faced>((services, client) => { client.BaseAddress = new Uri(builder.Configuration["OrdersUrl"]!); });
            builder.Services.AddHttpClient("named").ConfigureHttpClient(client => client.BaseAddress = new("http://named/v2"));
            builder.Services.AddHttpClient<Plain>();
            class Typed(HttpClient http) { public Task Run() => http.GetAsync("api/items"); }
            interface IFaced { }
            class Faced : IFaced { readonly HttpClient http; public Faced(HttpClient http) { this.http = http; } public Task Run() => http.GetAsync("/orders"); }
            class Named(IHttpClientFactory factory) {
                public Task Run() { var client = factory.CreateClient("named"); return client.GetAsync("x"); }
                public Task Other() => factory.CreateClient("other").GetAsync("y");
                public Task Loose() { using var client = factory.CreateClient(); return client.GetAsync("z"); }
            }
            class Plain(HttpClient http) { public Task Run() => http.GetAsync("p"); }
            """), [("Run", "GET", "https+http://catalog-api", "/api/items"), ("Run", "GET", "OrdersUrl", "/orders"), ("Run", "GET", "http://named", "/x"),
                   ("Other", "GET", "other", "/y"), ("Loose", "GET", "Named", "/z"), ("Run", "GET", "Plain", "/p")])

    def test_a_setting_or_a_field_names_the_base(self):
        self.assertEqual(self.requests("""\
            class Options { public string Url { get; set; } = null!; public string Fixed => "http://fixed"; public string Live => Environment.MachineName; }
            interface IPlace { string Host { get; set; } }
            class Api(HttpClient http, IConfiguration settings, Options options, IPlace place) {
                void Set() { place.Host = "http://sometimes"; }
                Task Y() => http.GetAsync(options.Live + "/y");
                Task Z() => http.GetAsync(place.Host + "/z");
                static string Shared = "http://one";
                string twice = "http://two";
                void Change() { twice = "http://three"; }
                Task A() => http.GetAsync(settings["Urls:Shop"] + "/a");
                Task B() => http.GetAsync($"{settings.GetValue<string>("ShopUrl") ?? "http://localhost"}/b");
                Task C() => http.GetAsync(Environment.GetEnvironmentVariable("SHOP") + "/c");
                Task D() => http.GetAsync(settings.GetSection("Urls").GetSection("Deep")["Shop"] + "/d");
                Task E() => http.GetAsync($"{options.Url}/e");
                Task F() => http.GetAsync(options.Fixed + "/f");
                Task G() => http.GetAsync(Shared.TrimEnd('/') + "/g/".TrimEnd('/'));
                Task H() => http.GetAsync(twice + "/h");
                Task I() { var url = "http://i/x"; url += "?page=1"; return http.GetAsync(url); }
                Task J(string all) => http.GetAsync(all);
                Task K() { var url = "http://i/x"; if (all) url = "http://j/x"; return http.GetAsync(url); }
                bool all;
            }
            """), [("Y", "GET", "Options.Live", "/y"), ("Z", "GET", "IPlace.Host", "/z"), ("A", "GET", "Urls:Shop", "/a"), ("B", "GET", "ShopUrl", "/b"), ("C", "GET", "SHOP", "/c"), ("D", "GET", "Urls:Deep:Shop", "/d"),
                   ("E", "GET", "Options.Url", "/e"), ("F", "GET", "http://fixed", "/f"), ("G", "GET", "http://one", "/g"),
                   ("H", "GET", "Api.twice", "/h"), ("I", "GET", "http://i", "/x"), ("J", "GET", None, None), ("K", "GET", None, None)])

    def test_the_caller_of_a_wrapper_sends_the_request(self):
        self.assertEqual(self.requests("""\
            interface IGate { Task Get(string path); }
            class Gate(HttpClient http) : IGate {
                public Task Get(string path) => Send(HttpMethod.Get, "http://shop/api/" + path);
                Task Send(HttpMethod method, string url) => http.SendAsync(new HttpRequestMessage(method, url));
            }
            class Screen(IGate gate) {
                public Task Orders() => gate.Get("orders");
                public Task One(int id) => gate.Get($"orders/{id}");
                public Task Any(string path) => gate.Get(path);
            }
            class ById(HttpClient http) {
                public Task Item(string id) => http.GetAsync("http://shop/items/" + id);
                public Task Use(Guid id) => Item(id.ToString());
            }
            """), [("Orders", "GET", "http://shop", "/api/orders"), ("One", "GET", "http://shop", "/api/orders/{}"),
                   ("Any", "GET", "http://shop", "/api/{}"), ("Item", "GET", "http://shop", "/items/{}")])

    def test_several_addresses_are_marked(self):
        self.scan("""\
            class Api(HttpClient http) {
                Task A(bool old) => http.GetAsync(old ? "http://shop/v1/x" : "http://shop/v2/x");
                Task B(int kind) => http.GetAsync("http://shop/" + kind switch { 1 => "one", _ => "two" });
            }
            """)
        self.assertEqual([(call["address"], call.get("conditional")) for call in self.graph["http_calls"]],
                         [("/v1/x", True), ("/v2/x", True), ("/one", True), ("/two", True)])

    def test_only_the_library_and_production_code_send_requests(self):
        self.assertEqual(self.requests({"app.cs": """\
            class HttpClientLike { public Task GetAsync(string url) => Task.CompletedTask; }
            class Api(HttpClientLike http) { Task Run() => http.GetAsync("http://shop/a"); }
            class Cache(Microsoft.Extensions.Caching.Distributed.IDistributedCache cache) { Task Run() => cache.GetAsync("http://shop/key"); }
            class Bad(HttpClient http) { Task Run() => http.GetAsync("http://shop/a"; }
            """, "tests/b.cs": "using NUnit.Framework;\nclass B { [Test] public void Run() { new HttpClient().GetAsync(\"http://shop/b\"); } }"}), [])

    def test_a_refit_interface_sends_its_requests(self):
        self.assertEqual(self.requests("""\
            using Refit;
            public interface IOrders {
                [Get("/orders/{id}?full=true")] Task One(int id);
                [Post("/orders")] Task Add([Body] object order);
                [Get("/files/{**path}")] Task File(string path);
            }
            class Start { void Run(IServiceCollection services) {
                services.AddRefitClient<IOrders>().ConfigureHttpClient(c => c.BaseAddress = new("https://orders.test/api"));
            } }
            public interface IOther { [Delete("/x")] Task Remove(); }
            """), [("One", "GET", "https://orders.test", "/api/orders/{}"), ("Add", "POST", "https://orders.test", "/api/orders"),
                   ("File", "GET", "https://orders.test", "/api/files/{}"), ("Remove", "DELETE", "IOther", "/x")])

    def test_grpc_joins_a_client_to_the_service(self):
        generated = """\
            namespace Shop.Grpc {
                public static partial class Basket {
                    static readonly string __ServiceName = "shop.v1.Basket";
                    static readonly object __Method_GetBasket = new();
                    static readonly object __Method_Drop = new();
                    public abstract partial class BasketBase {
                        public virtual Task<string> GetBasket(string request, object context) => throw new Exception();
                        public virtual Task<string> Drop(string request, object context) => throw new Exception();
                    }
                    public partial class BasketClient : global::Grpc.Core.ClientBase<BasketClient> {
                        public virtual Task<string> GetBasketAsync(string request) => GetBasketAsync(request, 1);
                        public virtual Task<string> GetBasketAsync(string request, int options) => null!;
                        public virtual string Drop(string request) => null!;
                    }
                }
            }
            """
        files = {"BasketGrpc.cs": generated, "app.cs": """\
            using Shop.Grpc;
            class BasketService : Basket.BasketBase {
                public override Task<string> GetBasket(string request, object context) => null!;
                public string GetBasket(int other) => "";
            }
            class Start { void Run(IServiceCollection services) { services.AddGrpcClient<Basket.BasketClient>(o => o.Address = new Uri("http://basket-api")); } }
            class Cart(Basket.BasketClient client) {
                public Task Show() => client.GetBasketAsync("");
                public string Empty() => client.Drop("");
            }
            """}
        self.assertEqual(self.routes(files), [("POST /shop.v1.Basket/GetBasket", 3, "GetBasket:3")])
        self.assertNotIn("ignore_case", next(node for node in self.graph["nodes"] if node["kind"] == "route"))
        self.assertEqual(self.requests(files), [("Show", "POST", "http://basket-api", "/shop.v1.Basket/GetBasket"),
                                                ("Empty", "POST", "http://basket-api", "/shop.v1.Basket/Drop")])

    def test_a_request_is_linked_to_the_code_of_another_server(self):
        web = self.scan('class Web(HttpClient http) { public Task Load() => http.GetAsync(Environment.GetEnvironmentVariable("SHOP") + "/API/orders/7"); }')
        shop = self.scan("""\
            [Route("api/[controller]")] public class OrdersController : ControllerBase { [HttpGet("{id:int}")] public string One(int id) => ""; }
            """)
        with tempfile.TemporaryDirectory() as folder:
            for name, graph in (("web", web), ("shop", shop)):
                (Path(folder) / f"{name}.json").write_text(json.dumps(graph), encoding="utf-8")
            (Path(folder) / "links.json").write_text(json.dumps({
                "repositories": {"web": "web.json", "shop": "shop.json"},
                "connections": [{"from": "web", "base": "SHOP", "to": "shop"}]}), encoding="utf-8")
            joined, _ = link_maps(Path(folder) / "links.json")
        names = {node["id"]: node["name"] for node in joined["nodes"]}
        self.assertIn(("Load", "GET /api/Orders/{id}"), [(names[edge["source"]], names[edge["target"]]) for edge in joined["edges"]
                                                         if edge["relation"] == "requests"])


if __name__ == "__main__":
    unittest.main()
