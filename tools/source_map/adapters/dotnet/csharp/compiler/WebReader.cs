using System.Text;
using System.Text.RegularExpressions;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

internal sealed record RouteOutput(
    string Name, int Line, int ByteColumn, Dictionary<string, string> Accepts, string HandlerName, int HandlerLine,
    int HandlerByteColumn, string? TargetPath, int? TargetIndex, string? Reason, bool Conditional, bool IgnoreCase);

internal sealed record RequestOutput(
    int? Caller, int Line, int ByteColumn, string? Method, string? Base, string? Address, bool Conditional);

// A part of a text that is known only at run time. Its own text is a name for it.
internal sealed record Hole(string Text, bool Named = false, IParameterSymbol? Given = null);

// A text in which each hole stands as a zero character, a character that no address contains.
internal sealed record Value(string Text, Hole[] Holes)
{
    public Value(string text) : this(text.Replace("\0", ""), []) { }
    public Value(Hole hole) : this("\0", [hole]) { }
    public bool Settled => Holes.Length == 0;
    public static Value operator +(Value left, Value right) =>
        new(left.Text + right.Text, [.. left.Holes, .. right.Holes]);
    public Value Cut(int start, int end) => new(Text[start..end],
        Holes[Text[..start].Count(letter => letter == '\0')..Text[..end].Count(letter => letter == '\0')]);
}

// A call of a function in the approved files. The call can name an interface method that the function implements.
internal sealed record Use(SyntaxNode Call, IMethodSymbol Method, bool Reduced);

// The call that supplies the parameters of a function, and the scope of that call.
internal sealed record Scope(Use Use, Scope? Outer);

/// <summary>Find the addresses that reach the code, and the addresses that the code calls. Nothing is run.</summary>
internal sealed class WebReader
{
    private const int MaxValues = 16;
    private const int MaxDepth = 8;
    private const string Core = "Microsoft.AspNetCore.Mvc", WebApi = "System.Web.Http", OldMvc = "System.Web.Mvc";
    private const string Builder = "Microsoft.AspNetCore.Builder";
    private static readonly string[] Verbs = ["DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"];
    private static readonly Dictionary<string, string> Constraints = new(StringComparer.OrdinalIgnoreCase)
    {
        ["int"] = "integer", ["long"] = "integer", ["guid"] = "guid", ["bool"] = "boolean", ["alpha"] = "letters",
        ["apiVersion"] = "version", ["required"] = "", ["minlength(1)"] = "",
    };

    private readonly Dictionary<SyntaxTree, SourceFile> files;
    private readonly Dictionary<SyntaxTree, SourceFile> targets;
    private readonly HashSet<SyntaxTree> supportTrees;
    private readonly Dictionary<SyntaxTree, CSharpCompilation> owners = [];
    private readonly Dictionary<SyntaxTree, HashSet<string>> imports = [];
    private readonly HashSet<SyntaxTree> tests = [];
    private readonly List<(SyntaxTree Tree, SyntaxNode Node)> nodes = [];
    private readonly Dictionary<(string, int), List<(SyntaxNode Call, bool Reduced)>> callers = [];
    private readonly Dictionary<(string, int), List<(ExpressionSyntax? Value, bool Adds)>> writes = [];
    // The base address of a client: by its variable, by the class that receives it ("T:"), or by its registered name ("N:").
    private readonly Dictionary<object, List<ExpressionSyntax>> servers = [];
    private readonly Dictionary<string, (string Path, HashSet<string> Methods)?> services = new(StringComparer.Ordinal);
    // A wide call tree has more ways to one value than anybody can visit. What is left open then counts as unknown.
    private int stepsLeft;
    private int callersLeft = 200_000;

    public WebReader(IEnumerable<CSharpCompilation> compilations, Dictionary<SyntaxTree, SourceFile> files,
        Dictionary<SyntaxTree, SourceFile> targets, HashSet<SyntaxTree> supportTrees, IEnumerable<GrpcService> remote)
    {
        (this.files, this.targets, this.supportTrees) = (files, targets, supportTrees);
        foreach (var service in remote)
            services[service.Name] = (service.Path, service.Methods.ToHashSet(StringComparer.Ordinal));
        foreach (var compilation in compilations)
        {
            // Without project context, all files share one compilation, so one test file says nothing about the others.
            var own = compilation.SyntaxTrees.Where(files.ContainsKey).ToArray();
            foreach (var tree in compilation.SyntaxTrees)
                owners[tree] = compilation;
            var testing = own.Where(tree => tree.GetRoot().DescendantNodes().OfType<AttributeSyntax>().Any(mark =>
                new[] { "Xunit", "NUnit.Framework", "Microsoft.VisualStudio.TestTools.UnitTesting" }.Any(space => Mark(mark, space)
                    is "Fact" or "Theory" or "Test" or "TestCase" or "TestMethod" or "DataTestMethod"))).ToArray();
            tests.UnionWith(testing.Length > 0 && compilation.AssemblyName != SourceFile.LooseAssembly ? own : testing);
        }
        foreach (var tree in files.Keys)
            foreach (var node in tree.GetRoot().DescendantNodes())
            {
                nodes.Add((tree, node));
                Observe(node);
            }
    }

    // The model that the calls were read with already knows most answers.
    private SemanticModel Model(SyntaxNode node) => files[node.SyntaxTree].Model!;

    private static (string, int)? Key(ISymbol? symbol)
    {
        symbol = ((symbol as IMethodSymbol)?.ReducedFrom ?? symbol)?.OriginalDefinition;
        return symbol?.DeclaringSyntaxReferences is [var first, ..] ? (first.SyntaxTree.FilePath, first.Span.Start) : null;
    }

    // Remember who calls each function, and every place that gives a variable, field or property its value.
    private void Observe(SyntaxNode node)
    {
        void Write(ISymbol? symbol, ExpressionSyntax? value, bool adds = false)
        {
            if (Key(symbol) is { } key)
                (writes.TryGetValue(key, out var known) ? known : writes[key] = []).Add((value, adds));
        }
        void Serve(object? name, ExpressionSyntax address)
        {
            if (name is not null)
                (servers.TryGetValue(name, out var known) ? known : servers[name] = []).Add(address);
        }
        // client.BaseAddress = address, for a variable or inside the registration of a client.
        if (node is AssignmentExpressionSyntax { Left: MemberAccessExpressionSyntax { Name.Identifier.ValueText: "BaseAddress" or "Address" } left, Right: var server }
            && Model(node).GetSymbolInfo(left.Expression).Symbol is { } client && !tests.Contains(node.SyntaxTree))
        {
            var lambda = client is IParameterSymbol { ContainingSymbol: IMethodSymbol { MethodKind: MethodKind.AnonymousFunction } inside }
                ? inside.DeclaringSyntaxReferences[0].GetSyntax() : null;
            if (lambda is null)
                Serve(Key(client), server);
            // ConfigureHttpClient(...) follows the registration that it completes.
            for (var step = (lambda?.Parent as ArgumentSyntax)?.Parent?.Parent; step is InvocationExpressionSyntax call;
                step = Receiver(call) is { } next ? Bare(next) : null)
                if (Called(call) is "AddHttpClient" or "AddRefitClient" or "AddGrpcClient")
                {
                    var generic = call.Expression.DescendantNodesAndSelf().OfType<GenericNameSyntax>().FirstOrDefault(item => item.Identifier.ValueText == Called(call));
                    foreach (var type in generic?.TypeArgumentList.Arguments ?? default)
                        Serve(Model(type).GetTypeInfo(type).Type is { } known ? $"T:{known.ToDisplayString()}" : null, server);
                    if (Argument(call, "name", 0) is { } name && Model(name).GetConstantValue(name) is { HasValue: true, Value: string text })
                        Serve($"N:{text}", server);
                    break;
                }
        }
        if (node is InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax { Name: GenericNameSyntax { Identifier.ValueText: "For" } target } made } rest
            && made.Expression.ToString().EndsWith("RestService", StringComparison.Ordinal) && Argument(rest, "hostUrl", 0) is { } host
            && Model(node).GetTypeInfo(host).Type?.SpecialType == SpecialType.System_String)
            Serve(Model(node).GetTypeInfo(target.TypeArgumentList.Arguments[0]).Type is { } known ? $"T:{known.ToDisplayString()}" : null, host);
        switch (node)
        {
            case InvocationExpressionSyntax or BaseObjectCreationExpressionSyntax or ConstructorInitializerSyntax
                or PrimaryConstructorBaseTypeSyntax:
                if (Model(node).GetSymbolInfo(node).Symbol is IMethodSymbol method && Key(method) is { } called)
                    (callers.TryGetValue(called, out var known) ? known : callers[called] = [])
                        .Add((node, method.ReducedFrom is not null));
                break;
            case AssignmentExpressionSyntax set:
                Write(Model(node).GetSymbolInfo(set.Left).Symbol, set.IsKind(SyntaxKind.SimpleAssignmentExpression)
                    || set.IsKind(SyntaxKind.AddAssignmentExpression) ? set.Right : null, !set.IsKind(SyntaxKind.SimpleAssignmentExpression));
                break;
            case VariableDeclaratorSyntax { Initializer: { } initial }:
                Write(Model(node).GetDeclaredSymbol(node), initial.Value);
                break;
            case PropertyDeclarationSyntax { Initializer: { } initial }:
                Write(Model(node).GetDeclaredSymbol(node), initial.Value);
                break;
            case ArgumentSyntax { RefKindKeyword.RawKind: not (int)SyntaxKind.None } argument:
                Write(Model(node).GetSymbolInfo(argument.Expression).Symbol, null);
                break;
        }
    }

    // The namespaces that a file can use without writing them out.
    private bool Imports(SyntaxTree tree, string space)
    {
        if (!imports.TryGetValue(tree, out var known))
        {
            var directives = owners[tree].SyntaxTrees.SelectMany(other => other.GetRoot().DescendantNodes(item =>
                item is CompilationUnitSyntax or BaseNamespaceDeclarationSyntax).OfType<UsingDirectiveSyntax>()
                .Where(item => other == tree || item.GlobalKeyword.IsKind(SyntaxKind.GlobalKeyword)));
            imports[tree] = known = directives.Where(item => item.Alias is null && item.StaticKeyword.IsKind(SyntaxKind.None))
                .Select(item => item.NamespaceOrType.ToString().Replace("global::", "")).ToHashSet(StringComparer.Ordinal);
        }
        return known.Contains(space);
    }

    // The name of a library type without its namespace. When the package is missing, the import of the file decides.
    private string? Library(ITypeSymbol? type, string space, SyntaxNode place) => type is null ? null
        : type.TypeKind != TypeKind.Error ? type.ContainingNamespace?.ToDisplayString() == space && Key(type) is null ? type.Name : null
        : type.ToDisplayString().StartsWith(space + ".", StringComparison.Ordinal) || Imports(place.SyntaxTree, space) ? type.Name : null;

    // The name of a library attribute such as "HttpGet". An attribute that the project derives from one ends with "*".
    private string? Mark(AttributeSyntax mark, string space)
    {
        var type = Model(mark).GetSymbolInfo(mark).Symbol?.ContainingType ?? Model(mark).GetTypeInfo(mark).Type;
        if (type is null or { TypeKind: TypeKind.Error })
        {
            var written = mark.Name.ToString();
            var name = written[(written.LastIndexOf('.') + 1)..];
            return written == $"{space}.{name}" || !written.Contains('.') && Imports(mark.SyntaxTree, space)
                ? name.EndsWith("Attribute", StringComparison.Ordinal) ? name[..^9] : name : null;
        }
        for (var step = type; step is not null; step = step.BaseType)
            // A test can declare the attribute itself, so here a type of the project counts too.
            if (step.ContainingNamespace?.ToDisplayString() == space)
                return step.Name.Replace("Attribute", "") + (ReferenceEquals(step, type) ? "" : "*");
        return null;
    }

    private static ExpressionSyntax Bare(ExpressionSyntax expression)
    {
        while (true)
        {
            var inner = expression switch
            {
                ParenthesizedExpressionSyntax item => item.Expression,
                CastExpressionSyntax item => item.Expression,
                AwaitExpressionSyntax item => item.Expression,
                PostfixUnaryExpressionSyntax { RawKind: (int)SyntaxKind.SuppressNullableWarningExpression } item => item.Operand,
                _ => null,
            };
            if (inner is null)
                return expression;
            expression = inner;
        }
    }

    private static ArgumentListSyntax? Arguments(SyntaxNode call) => call.ChildNodes().OfType<ArgumentListSyntax>().FirstOrDefault();

    private static ExpressionSyntax? Receiver(SyntaxNode call) => (call as InvocationExpressionSyntax)?.Expression switch
    {
        MemberAccessExpressionSyntax member => member.Expression,
        MemberBindingExpressionSyntax => call.Ancestors().OfType<ConditionalAccessExpressionSyntax>().FirstOrDefault()?.Expression,
        _ => null,
    };

    private static string Called(SyntaxNode call) => (call as InvocationExpressionSyntax)?.Expression switch
    {
        MemberAccessExpressionSyntax member => member.Name.Identifier.ValueText,
        MemberBindingExpressionSyntax member => member.Name.Identifier.ValueText,
        SimpleNameSyntax name => name.Identifier.ValueText,
        _ => "",
    };

    private static ExpressionSyntax? Argument(SyntaxNode call, string name, int index)
    {
        var given = Arguments(call)?.Arguments ?? default;
        return given.FirstOrDefault(item => item.NameColon?.Name.Identifier.ValueText == name)?.Expression
            ?? (index >= 0 && index < given.Count && given[index].NameColon is null ? given[index].Expression : null);
    }

    // The library method of a call. The compiler can know its class even when an argument has an unknown type.
    private IMethodSymbol? Bound(SyntaxNode call)
    {
        var info = Model(call).GetSymbolInfo(call);
        return info.Symbol as IMethodSymbol ?? (info.CandidateSymbols.Select(item => item.ContainingType)
            .Distinct(SymbolEqualityComparer.Default).Count() == 1 ? info.CandidateSymbols[0] as IMethodSymbol : null);
    }

    // The expressions that a function or a property can return.
    private static IEnumerable<ExpressionSyntax> Results(SyntaxNode declaration)
    {
        var body = declaration switch
        {
            MethodDeclarationSyntax item => (SyntaxNode?)item.ExpressionBody?.Expression ?? item.Body,
            LocalFunctionStatementSyntax item => (SyntaxNode?)item.ExpressionBody?.Expression ?? item.Body,
            PropertyDeclarationSyntax { ExpressionBody: { } arrow } => arrow.Expression,
            PropertyDeclarationSyntax item when item.AccessorList?.Accessors.FirstOrDefault(entry =>
                entry.IsKind(SyntaxKind.GetAccessorDeclaration)) is { } getter => (SyntaxNode?)getter.ExpressionBody?.Expression ?? getter.Body,
            _ => null,
        };
        return body is null || Damaged(body) ? [] : body is ExpressionSyntax result ? [result]
            : body.DescendantNodes(item => item is not (AnonymousFunctionExpressionSyntax or LocalFunctionStatementSyntax))
                .OfType<ReturnStatementSyntax>().Select(item => item.Expression).OfType<ExpressionSyntax>();
    }

    // The parser can move a statement into another block when a function has a syntax error.
    private static bool Damaged(SyntaxNode node)
    {
        var around = node.AncestorsAndSelf().FirstOrDefault(item => item is BaseMethodDeclarationSyntax or PropertyDeclarationSyntax
            or LocalFunctionStatementSyntax or GlobalStatementSyntax) ?? node;
        return around.ContainsDiagnostics && around.GetDiagnostics().Any(item => item.Severity == DiagnosticSeverity.Error);
    }

    private SyntaxNode? Declared(ISymbol symbol) => symbol.OriginalDefinition.DeclaringSyntaxReferences is [var only]
        && files.ContainsKey(only.SyntaxTree) ? only.GetSyntax() : null;

    // The calls of a function, also through an interface that it implements or a method that it replaces.
    private IEnumerable<Use> Callers(IMethodSymbol method)
    {
        var names = new List<IMethodSymbol> { method };
        for (var replaced = method.OverriddenMethod; replaced is not null; replaced = replaced.OverriddenMethod)
            names.Add(replaced);
        names.AddRange(method.ContainingType?.AllInterfaces.SelectMany(item => item.GetMembers(method.Name)).OfType<IMethodSymbol>()
            .Where(item => SymbolEqualityComparer.Default.Equals(method.ContainingType.FindImplementationForInterfaceMember(item), method)) ?? []);
        return names.Select(item => Key(item)).Distinct().Where(key => key is not null && callers.ContainsKey(key.Value))
            .SelectMany(key => callers[key!.Value]).Where(item => !tests.Contains(item.Call.SyntaxTree) && !Damaged(item.Call))
            .Select(item => new Use(item.Call, method, item.Reduced));
    }

    private static List<Value> Join(IEnumerable<List<Value>> groups)
    {
        var values = new List<Value> { new("") };
        foreach (var group in groups)
        {
            values = values.SelectMany(left => group.Select(right => left + right)).ToList();
            if (values.Count > MaxValues)
                return [new(new Hole("<many>"))];
        }
        return values;
    }

    // Every text that an expression can have. A router counts as the text of its prefix.
    private List<Value> Text(ExpressionSyntax expression, Scope? scope, int depth)
    {
        expression = Bare(expression);
        var model = Model(expression);
        var source = expression.ToString();
        var unknown = new List<Value> { new(new Hole(source.Length <= 200 ? source : "<expression>")) };
        if (model.GetConstantValue(expression) is { HasValue: true } constant)
            return [new(Convert.ToString(constant.Value, System.Globalization.CultureInfo.InvariantCulture) ?? "")];
        if (--stepsLeft < 0 || depth > MaxDepth)
            return unknown;
        var type = model.GetTypeInfo(expression).Type;
        // The application itself has no prefix, wherever the value comes from.
        if (Library(type, Builder, expression) == "WebApplication")
            return [new("")];
        // An empty result only stands for a value that is missing.
        List<Value> Any(IEnumerable<ExpressionSyntax> results, Scope? inner, bool router = false)
        {
            var values = results.Take(MaxValues + 1).SelectMany(item => Text(item, inner, depth + 1))
                .Where(item => item.Text != "" || router).DistinctBy(item => (item.Text, string.Join("\0", item.Holes.Select(hole => hole.Text)))).ToList();
            return values.Count is 0 or > MaxValues ? unknown : values;
        }
        switch (expression)
        {
            case InterpolatedStringExpressionSyntax item:
                return Join(item.Contents.Select(part => part switch
                {
                    InterpolatedStringTextSyntax text => [new Value(text.TextToken.ValueText)],
                    InterpolationSyntax { FormatClause: null, AlignmentClause: null } hole => Text(hole.Expression, scope, depth),
                    _ => unknown,
                }));
            case BinaryExpressionSyntax { RawKind: (int)SyntaxKind.AddExpression } item:
                return Join([Text(item.Left, scope, depth), Text(item.Right, scope, depth)]);
            case BinaryExpressionSyntax { RawKind: (int)SyntaxKind.CoalesceExpression } item:
                // The right side only replaces a setting that is missing.
                return Text(item.Left, scope, depth);
            case ConditionalExpressionSyntax item:
                return Any([item.WhenTrue, item.WhenFalse], scope);
            case SwitchExpressionSyntax item:
                return Any(item.Arms.Select(arm => arm.Expression).Where(arm => arm is not ThrowExpressionSyntax), scope);
            case InvocationExpressionSyntax item when Bound(item) is { } method:
                var receiver = Receiver(item);
                if (method.ContainingNamespace?.ToDisplayString() == Builder && method.Name == "MapGroup" && Key(method) is null)
                    return Argument(item, "prefix", method.ReducedFrom is null && !method.IsExtensionMethod || method.ReducedFrom is not null ? 0 : 1) is { } prefix
                        && (receiver ?? Argument(item, "endpoints", 0)) is { } around
                        ? Join([Text(around, scope, depth), [new("/")], Text(prefix, scope, depth)]) : unknown;
                if (Declared(method) is { } declared)
                    return Any(Results(declared), new Scope(new Use(item, method.ReducedFrom ?? method, method.ReducedFrom is not null), scope), Router(type));
                // A library method that gives back its own router adds no prefix, for example RequireAuthorization.
                if (receiver is not null && Router(type) && Router(model.GetTypeInfo(receiver).Type))
                    return Text(receiver, scope, depth);
                var first = Arguments(item)?.Arguments.FirstOrDefault()?.Expression;
                switch ($"{method.ContainingType.ToDisplayString()}.{method.Name}")
                {
                    case "string.Format" when first is not null && Text(first, scope, depth) is [{ Settled: true } format]:
                        var rest = item.ArgumentList.Arguments.Skip(1).Select(entry => entry.Expression).ToArray();
                        return Join(Regex.Matches(format.Text, @"\{\{|\}\}|\{(\d+)\}|[^{}]+|.").Select(piece => piece.Groups[1].Success
                            ? int.TryParse(piece.Groups[1].Value, out var place) && place < rest.Length ? Text(rest[place], scope, depth) : unknown
                            : piece.Value is "{{" or "}}" ? [new(piece.Value[..1])] : piece.Value is "{" or "}" ? unknown : new List<Value> { new(piece.Value) }));
                    case "string.Concat":
                        return Join(item.ArgumentList.Arguments.Select(entry => Text(entry.Expression, scope, depth)));
                    case "string.TrimEnd" or "string.TrimStart" or "string.Trim" when receiver is not null:
                        var letters = item.ArgumentList.Arguments.Select(entry => model.GetConstantValue(entry.Expression)).ToArray();
                        if (letters.Any(entry => !entry.HasValue))
                            return unknown;
                        var cut = string.Concat(letters.Select(entry => entry.Value)) is { Length: > 0 } some ? some.ToCharArray() : [' '];
                        // Only fixed text can lose a character here. A setting may or may not have one, which changes nothing.
                        return Text(receiver, scope, depth).Select(value => value.Cut(
                            method.Name == "TrimEnd" ? 0 : value.Text.Length - value.Text.TrimStart(cut).Length,
                            method.Name == "TrimStart" ? value.Text.Length : Math.Max(value.Text.TrimEnd(cut).Length, value.Text.Length - value.Text.TrimStart(cut).Length))).ToList();
                    case "string.ToString" or "System.Uri.ToString" when receiver is not null:
                        return Text(receiver, scope, depth);
                    case "System.Uri.EscapeDataString" or "System.Web.HttpUtility.UrlEncode" or "System.Net.WebUtility.UrlEncode" when first is not null:
                        return Text(first, scope, depth) is not [{ } plain] ? unknown
                            : plain.Settled ? [new(Uri.EscapeDataString(plain.Text))] : plain.Text == "\0" ? [plain] : unknown;
                    case "Microsoft.AspNetCore.WebUtilities.QueryHelpers.AddQueryString" when first is not null:
                        return Text(first, scope, depth);
                    case "System.Environment.GetEnvironmentVariable" when first is not null && Text(first, scope, depth) is [{ Settled: true } variable]:
                        return [new(new Hole(variable.Text, Named: true))];
                }
                break;
            // Without its package, the compiler does not know the type of new(address).
            case BaseObjectCreationExpressionSyntax item when (type?.ToDisplayString() is "System.Uri" or "System.Net.Http.HttpMethod"
                || item is ImplicitObjectCreationExpressionSyntax && type is null or { TypeKind: TypeKind.Error })
                && Arguments(item)?.Arguments is [{ Expression: { } origin }, ..] written:
                return written.Count > 1 && model.GetTypeInfo(origin).Type?.ToDisplayString() == "System.Uri"
                    ? Text(origin, scope, depth).SelectMany(start => Text(written[1].Expression, scope, depth).Select(end => Combine(start, end))).ToList()
                    : Text(origin, scope, depth);
        }
        // A setting has the names of its sections in front, as in configuration.GetSection("Urls")["Shop"].
        var keys = new List<string>();
        for (ExpressionSyntax? step = expression; step is not null;)
        {
            var (key, from) = step switch
            {
                ElementAccessExpressionSyntax { ArgumentList.Arguments: [var entry] } item => (entry.Expression, item.Expression),
                InvocationExpressionSyntax item when Called(item) is "GetSection" or "GetRequiredSection" or "GetValue" or "GetConnectionString" =>
                    (Arguments(item)?.Arguments.FirstOrDefault()?.Expression, Receiver(item)),
                MemberAccessExpressionSyntax { Name.Identifier.ValueText: "Value" } item => ((ExpressionSyntax?)null, item.Expression),
                _ => (null, null),
            };
            if (from is null || !(model.GetTypeInfo(from).Type is { } holder && holder.AllInterfaces.Append(holder).Any(entry =>
                    entry.ToDisplayString() is "Microsoft.Extensions.Configuration.IConfiguration" or "System.Collections.Specialized.NameValueCollection")
                || from.ToString().EndsWith("ConfigurationManager.AppSettings", StringComparison.Ordinal)))
                break;
            if (key is not null)
            {
                if (model.GetConstantValue(key) is not { HasValue: true, Value: string name })
                    return unknown;
                keys.Insert(0, name);
            }
            step = Bare(from);
        }
        if (keys.Count > 0)
            return [new(new Hole(string.Join(':', keys), Named: true))];
        if (model.GetSymbolInfo(expression).Symbol is not { } symbol)
            return unknown;
        if (symbol is IPropertySymbol { IsStatic: true } && symbol.ContainingType.ToDisplayString() == "System.Net.Http.HttpMethod")
            return [new(symbol.Name.ToUpperInvariant())];
        if (symbol is IPropertySymbol { Name: "AbsoluteUri" or "OriginalString" } && symbol.ContainingType.ToDisplayString() == "System.Uri"
            && expression is MemberAccessExpressionSyntax address)
            return Text(address.Expression, scope, depth);
        if (symbol is IFieldSymbol && symbol.ContainingType.ToDisplayString() == "Microsoft.AspNetCore.Http.HttpMethods" && Key(symbol) is null)
            return [new(symbol.Name.ToUpperInvariant())];
        if (symbol is IParameterSymbol parameter && !writes.ContainsKey(Key(parameter) ?? default))
        {
            if (parameter.ContainingSymbol is not IMethodSymbol function)
                return unknown;
            for (var step = scope; step is not null; step = step.Outer)
                if (Key(step.Use.Method) == Key(function) && !function.MethodKind.Equals(MethodKind.AnonymousFunction))
                {
                    // In the call of an extension method, the object in front of the dot is the first argument.
                    var passed = step.Use.Reduced && parameter.Ordinal == 0 ? Receiver(step.Use.Call)
                        : Argument(step.Use.Call, parameter.Name, parameter.Ordinal - (step.Use.Reduced ? 1 : 0));
                    return parameter.IsParams ? unknown : passed is not null ? Text(passed, step.Outer, depth + 1)
                        : parameter.HasExplicitDefaultValue ? [new(parameter.ExplicitDefaultValue?.ToString() ?? "")] : unknown;
                }
            if (function.MethodKind == MethodKind.Constructor)
            {
                // The object keeps this value. It is settled when only one place creates such an object.
                var made = Callers(function).Take(2).ToArray();
                var once = made.Length == 1 && Argument(made[0].Call, parameter.Name, parameter.Ordinal) is { } single ? Text(single, null, depth + 1) : unknown;
                return once is [{ Text: "\0", Holes: [{ Named: false }] }]
                    ? [new(new Hole($"{function.ContainingType.ToDisplayString()}.{parameter.Name}", Named: true))] : once;
            }
            // ASP.NET passes the application itself to this function.
            if (function.MethodKind == MethodKind.AnonymousFunction)
                return function.DeclaringSyntaxReferences[0].GetSyntax().Parent is ArgumentSyntax { Parent.Parent: InvocationExpressionSyntax around }
                    && Called(around) == "UseEndpoints" && Bound(around)?.ContainingNamespace?.ToDisplayString() == Builder ? [new("")] : unknown;
            return [new(unknown[0].Holes[0] with { Given = parameter })];
        }
        if (symbol is IFieldSymbol or IPropertySymbol && Key(symbol) is not null)
            unknown = [new(new Hole($"{symbol.ContainingType.ToDisplayString()}.{symbol.Name}", Named: true))];
        // Whoever implements an interface decides what its property returns.
        if (symbol is IPropertySymbol { ContainingType.TypeKind: TypeKind.Interface })
            return unknown;
        if (symbol is IPropertySymbol && Declared(symbol) is PropertyDeclarationSyntax property && Results(property).ToArray() is { Length: > 0 } results)
            return Any(results, null) is var own && own is [{ Text: "\0", Holes: [{ Named: false }] }] ? unknown : own;
        // An empty text only holds the place of the value, and a query that is added later does not change where a request goes.
        var sources = (Key(symbol) is { } place && writes.TryGetValue(place, out var found) ? found : []).Where(entry => entry.Value is null
            || !(entry.Adds ? Text(entry.Value, scope, depth + 1).All(value => value.Text is ['?' or '&', ..])
                : Model(entry.Value).GetConstantValue(Bare(entry.Value)) is { HasValue: true, Value: null or "" })).ToArray();
        if (sources is not [{ Value: { } assigned, Adds: false }] || symbol is IParameterSymbol)
            return unknown;
        var given = Text(assigned, scope, depth + 1);
        return given is [{ Text: "\0", Holes: [{ Named: false, Given: null }] }] ? unknown : given;
    }

    // Join an address to the address of its server in the way of HttpClient: a slash at its start replaces the path of the server.
    private static Value Combine(Value start, Value end)
    {
        if (end.Text.StartsWith('\0') || end.Text.Contains("://"))
            return end;
        var host = Regex.Match(start.Text, @"^(?:\0|[^/?#]*://[^/?#]*)").Length;
        if (end.Text.StartsWith('/'))
            return start.Cut(0, host) + end;
        var path = start.Text.IndexOfAny(['?', '#']) is var query and >= 0 ? start.Cut(0, query) : start;
        var last = path.Text.LastIndexOf('/');
        return end.Text == "" ? path : (last < host ? path + new Value("/") : path.Cut(0, last + 1)) + end;
    }

    // The addresses of the server that a client talks to, and a name for the client.
    private (List<Value> Addresses, string Name) Server(ExpressionSyntax? client, SyntaxNode place, Scope? scope)
    {
        List<Value> Known(object? key) => key is not null && servers.TryGetValue(key, out var found)
            ? found.SelectMany(item => Text(item, null, 0)).DistinctBy(item => item.Text).ToList() : [];
        var around = Model(place).GetEnclosingSymbol(place.SpanStart)?.ContainingType?.ToDisplayString() ?? "";
        for (var step = 0; client is not null && step < MaxDepth; step++)
        {
            client = Bare(client);
            if (client is BaseObjectCreationExpressionSyntax made)
            {
                var set = made.Initializer?.Expressions.OfType<AssignmentExpressionSyntax>().FirstOrDefault(item => item.Left.ToString() == "BaseAddress");
                // A gRPC client gets its server from a channel.
                if (set is null && Arguments(made)?.Arguments.FirstOrDefault()?.Expression is { } channel && Model(channel).GetTypeInfo(channel).Type?.Name.EndsWith("Channel") == true)
                {
                    client = channel;
                    continue;
                }
                return (set is null ? [] : Text(set.Right, scope, 0), around);
            }
            if (client is InvocationExpressionSyntax call)
            {
                if (Called(call) == "ForAddress" && Argument(call, "address", 0) is { } address)
                    return (Text(address, scope, 0), around);
                if (Called(call) == "CreateClient" && Bound(call)?.ContainingType.Name is "IHttpClientFactory" or "HttpClientFactoryExtensions")
                    return Argument(call, "name", 0) is { } given && Text(given, scope, 0) is [{ Settled: true } name] ? (Known($"N:{name.Text}"), name.Text) : ([], around);
                if (Bound(call) is not { } method || Declared(method) is not { } declared
                    || Results(declared).DistinctBy(item => item.ToString()).ToArray() is not [var result])
                    break;
                (client, scope) = (result, new Scope(new Use(call, method.ReducedFrom ?? method, method.ReducedFrom is not null), scope));
                continue;
            }
            if (Model(client).GetSymbolInfo(client).Symbol is not { } symbol)
                break;
            if (Known(Key(symbol)) is { Count: > 0 } direct)
                return (direct, around);
            if (symbol is IParameterSymbol { ContainingSymbol: IMethodSymbol { MethodKind: MethodKind.Constructor } })
                return (Known($"T:{symbol.ContainingType.ToDisplayString()}"), symbol.ContainingType.ToDisplayString());
            if (symbol is IParameterSymbol parameter)
            {
                var use = scope;
                while (use is not null && Key(use.Use.Method) != Key(parameter.ContainingSymbol))
                    use = use.Outer;
                (client, scope) = (use is null ? null : use.Use.Reduced && parameter.Ordinal == 0 ? Receiver(use.Use.Call)
                    : Argument(use.Use.Call, parameter.Name, parameter.Ordinal - (use.Use.Reduced ? 1 : 0)), use?.Outer);
                continue;
            }
            if (Declared(symbol) is PropertyDeclarationSyntax property && Results(property).ToArray() is [var got])
                client = got;
            else if (Key(symbol) is { } key && writes.TryGetValue(key, out var sources) && sources is [{ Value: { } source }])
                client = source;
            else
                return ([], symbol is ILocalSymbol ? around : $"{symbol.ContainingType?.ToDisplayString()}.{symbol.Name}");
        }
        return ([], around);
    }

    // The path and the methods of a gRPC service, from the code that the gRPC tool writes or from the project context.
    private (string Path, HashSet<string> Methods)? Service(INamedTypeSymbol? type)
    {
        if (type is null)
            return null;
        if (!services.TryGetValue(type.ToDisplayString(), out var known))
        {
            var names = type.GetMembers().OfType<IFieldSymbol>().ToArray();
            var path = names.Where(item => item.Name == "__ServiceName").Select(item => (Declared(item) as VariableDeclaratorSyntax)?.Initializer?.Value)
                .OfType<LiteralExpressionSyntax>().Select(item => item.Token.ValueText).FirstOrDefault();
            services[type.ToDisplayString()] = known = path is null ? null
                : (path, names.Where(item => item.Name.StartsWith("__Method_", StringComparison.Ordinal)).Select(item => item.Name[9..]).ToHashSet(StringComparer.Ordinal));
        }
        return known;
    }

    private static bool Router(ITypeSymbol? type) => type is not null
        && type.AllInterfaces.Append(type).Any(item => item.ToDisplayString() == "Microsoft.AspNetCore.Routing.IEndpointRouteBuilder");

    // Whether something decides at run time if the code around this place gets here.
    private static bool Conditional(SyntaxNode node)
    {
        for (var step = node; step.Parent is { } parent; step = parent)
        {
            if (parent is IfStatementSyntax choice && choice.Condition != step || parent is SwitchSectionSyntax or CatchClauseSyntax
                or SwitchExpressionArmSyntax || parent is ConditionalExpressionSyntax ternary && ternary.Condition != step
                || parent is ForStatementSyntax or CommonForEachStatementSyntax or WhileStatementSyntax)
                return true;
            // An earlier statement can leave the function.
            var before = parent is BlockSyntax block ? block.Statements.TakeWhile(item => item != step)
                : parent is CompilationUnitSyntax unit ? unit.Members.TakeWhile(item => item != step).OfType<GlobalStatementSyntax>().Select(item => item.Statement) : [];
            if (before.Any(item => item is not LocalFunctionStatementSyntax && item.DescendantNodesAndSelf(inner =>
                inner is not (AnonymousFunctionExpressionSyntax or LocalFunctionStatementSyntax)).Any(inner => inner is ReturnStatementSyntax)))
                return true;
            if (parent is BaseMethodDeclarationSyntax or LocalFunctionStatementSyntax or AnonymousFunctionExpressionSyntax)
                return false;
        }
        return false;
    }

    // Add one route for a method and an address. The route stands at the place that registers it.
    private void Add(SyntaxNode place, int position, string verb, string template, string label, int labelAt,
        (string? Path, int? Index, string? Reason) target, bool conditional, bool ignoreCase = true)
    {
        var file = files[place.SyntaxTree];
        // Write the template of ASP.NET as an address. Constraints say which text a parameter accepts.
        var accepts = new Dictionary<string, string>();
        var path = new StringBuilder("/");
        var valid = true;
        for (var index = 0; index < template.Length && valid; index++)
        {
            var letter = template[index];
            if (letter is '{' or '}' && index + 1 < template.Length && template[index + 1] == letter)
                index++; // A doubled brace is the brace itself.
            else if (letter == '{')
            {
                var end = index + 1;
                for (; end < template.Length && template[end] != '}'; end++)
                    if (template[end] == '{' && ++end < template.Length && template[end] == '{')
                        // A regular expression in a constraint doubles its own braces.
                        end = template.IndexOf("}}", end, StringComparison.Ordinal) is var close and > 0 ? close + 1 : template.Length;
                var inner = end < template.Length ? template[(index + 1)..end] : "";
                var key = inner.TrimStart('*').Split(':', '=', '?')[0];
                var rules = inner.Split('=')[0].TrimEnd('?').Split(':').Skip(1).Select(rule => Constraints.GetValueOrDefault(rule, "other"))
                    .Where(rule => rule != "").ToArray();
                valid = key != "";
                if (valid && rules.Length > 0)
                    accepts[key] = rules.Length == 1 ? rules[0] : "other";
                if (valid)
                    path.Append('{').Append(inner[0] == '*' ? "*" : "").Append(key)
                        .Append(inner[0] != '*' && (inner.EndsWith('?') || inner.Contains('=')) ? "?" : "").Append('}');
                index = end;
                continue;
            }
            valid = valid && letter is not ('?' or '#') && (letter != '}' || template[index - 1] == '}') && !char.IsControl(letter);
            if (letter != '/' || path[^1] != '/')
                path.Append(letter);
        }
        // ASP.NET ignores a slash at the end.
        if (!valid || SourceFile.SafeText($"{verb} {(path.Length > 1 ? path.ToString().TrimEnd('/') : "/")}") is not { } name)
        {
            file.Report("dynamic_route", position);
            return;
        }
        var (line, column) = file.Position(position);
        var (labelLine, labelColumn) = file.Position(labelAt);
        var entry = new RouteOutput(name, line, column, accepts, label, labelLine, labelColumn, target.Path, target.Index, target.Reason,
            conditional, ignoreCase);
        if (!file.Output.Routes.Any(item => item.Name == name && item.Line == line && item.ByteColumn == column))
            file.Output.Routes.Add(entry);
    }

    /// <summary>Record each HTTP request at the function that settles its address.</summary>
    public void ReadRequests()
    {
        void Record(SyntaxNode place, int position, IReadOnlyCollection<(string? Method, string? Base, string? Address)> sent)
        {
            var file = files[place.SyntaxTree];
            var (line, column) = file.Position(position);
            foreach (var (method, server, address) in sent)
                file.Output.Requests.Add(new RequestOutput(file.FindIndex(place, callableOnly: true), line, column, method, server, address, sent.Count > 1));
        }
        // Split a whole address into the server and the path. Without any fixed text of its own it would fit almost any route.
        static (string? Base, string? Address) Split(Value whole)
        {
            var match = Regex.Match(whole.Text, @"^(\0|[A-Za-z][A-Za-z0-9+.-]*://[^/?#\0]+)?(/(?:[^/?#][^?#]*)?)");
            var path = Regex.Replace(match.Groups[2].Value, "\0+", "{}");
            var server = match.Groups[1].Value;
            if (server == "\0")
                server = whole.Holes[0].Text;
            else if (server.IndexOf("://", StringComparison.Ordinal) is var end and > 0)
                // An address in the source can hold a password, which must not reach the map.
                server = (server[..(end + 3)] + server[(end + 3)..].Split('@')[^1]).ToLowerInvariant();
            return !match.Success || server.Length > 200 || path.Length > 2000 || SourceFile.SafeText(path + server) is null
                || !path.Split('/').Any(part => part != "" && !part.Contains("{}")) ? (null, null) : (server, path);
        }

        foreach (var (tree, node) in nodes)
        {
            if (tests.Contains(tree) || node is not (InvocationExpressionSyntax or BaseObjectCreationExpressionSyntax or MethodDeclarationSyntax) || Damaged(node))
                continue;
            if (node is MethodDeclarationSyntax { Parent: InterfaceDeclarationSyntax contract } offered)
            {
                // Refit writes the code of this method. It adds the address to the path of the server.
                foreach (var mark in offered.AttributeLists.SelectMany(item => item.Attributes))
                    if (Mark(mark, "Refit") is { } verb && Verbs.Contains(verb.ToUpperInvariant()) && mark.ArgumentList?.Arguments is [{ } first, ..]
                        && Model(mark).GetConstantValue(first.Expression) is { HasValue: true, Value: string template }
                        && Model(node).GetDeclaredSymbol(contract) is { } owner)
                    {
                        stepsLeft = 500;
                        var path = Regex.Split(template.Split('?')[0], @"\{[^{}]*\}");
                        var end = Enumerable.Range(1, path.Length - 1).Aggregate(new Value(path[0]), (text, index) => text + new Value(new Hole("")) + new Value(path[index]));
                        var known = servers.TryGetValue($"T:{owner.ToDisplayString()}", out var found) ? found.SelectMany(item => Text(item, null, 0)).ToList() : [];
                        Record(node, mark.SpanStart, (known.Count > 0 ? known : [new(new Hole(owner.ToDisplayString()))])
                            .Select(start => Split(start.Cut(0, start.Text.TrimEnd('/').Length) + end)).Distinct().Select(item => ((string?)verb.ToUpperInvariant(), item.Base, item.Address)).ToArray());
                    }
                continue;
            }
            if (node is MethodDeclarationSyntax)
                continue;

            var receiver = Receiver(node);
            var holder = receiver is null ? null : Model(node).GetTypeInfo(receiver).Type as INamedTypeSymbol;
            var name = Called(node);
            // The client of a gRPC service has one method for each method of the service, and a second one that waits for the answer.
            if (holder?.ContainingType is { } remote && holder.Name == remote.Name + "Client" && Service(remote) is { } service)
            {
                var called = service.Methods.Contains(name) ? name : name.EndsWith("Async", StringComparison.Ordinal) && service.Methods.Contains(name[..^5]) ? name[..^5] : null;
                if (called is null)
                    continue;
                stepsLeft = 500;
                var (addresses, label) = servers.TryGetValue($"T:{holder.ToDisplayString()}", out var found)
                    ? (found.SelectMany(item => Text(item, null, 0)).ToList(), "") : Server(receiver, node, null);
                Record(node, node.SpanStart, (addresses.Count > 0 ? addresses : [new(new Hole(label == "" ? holder.ToDisplayString() : label))])
                    .Select(start => Split(Combine(start, new Value($"/{service.Path}/{called}")))).Distinct().Select(item => ((string?)"POST", item.Base, item.Address)).ToArray());
                continue;
            }

            ExpressionSyntax? verbAt = null, addressAt = null, client = null;
            string? fixedVerb = null;
            var unknownVerb = false;
            var unknownAddress = false;
            if (node is BaseObjectCreationExpressionSyntax message)
            {
                if (Model(node).GetTypeInfo(node).Type?.ToDisplayString() != "System.Net.Http.HttpRequestMessage")
                    continue;
                verbAt = Argument(node, "method", 0);
                addressAt = Argument(node, "requestUri", 1);
                // The same values can follow in the braces, or in later statements for the variable that holds the message.
                var held = (message.Parent as EqualsValueClauseSyntax)?.Parent is VariableDeclaratorSyntax declarator ? Model(node).GetDeclaredSymbol(declarator) : null;
                var member = node.Ancestors().FirstOrDefault(item => item is MemberDeclarationSyntax or LocalFunctionStatementSyntax);
                var later = held is null || member is null ? [] : member.DescendantNodes().OfType<AssignmentExpressionSyntax>().Where(item =>
                    item.Left is MemberAccessExpressionSyntax left && SymbolEqualityComparer.Default.Equals(Model(node).GetSymbolInfo(left.Expression).Symbol, held));
                foreach (var sets in (message.Initializer?.Expressions.OfType<AssignmentExpressionSyntax>() ?? []).Concat(later)
                    .GroupBy(set => set.Left.ToString().Split('.')[^1]))
                {
                    if (sets.Key is not ("Method" or "RequestUri"))
                        continue;
                    var set = sets.First();
                    // A message can be sent before a later write or changed on only one branch.
                    // Follow only one unconditional initialization before any use; otherwise keep the value open.
                    var usedBefore = held is not null && member is not null && member.DescendantNodes().OfType<IdentifierNameSyntax>()
                        .Any(use => use.SpanStart > message.Span.End && use.SpanStart < set.SpanStart
                            && SymbolEqualityComparer.Default.Equals(Model(use).GetSymbolInfo(use).Symbol, held));
                    var uncertain = sets.Count() != 1 || Conditional(set) || usedBefore;
                    if (sets.Key == "Method")
                    {
                        unknownVerb = verbAt is not null || uncertain;
                        verbAt = set.Right;
                    }
                    else
                    {
                        unknownAddress = addressAt is not null || uncertain;
                        addressAt = set.Right;
                    }
                }
            }
            else
            {
                var bound = Bound(node);
                if (holder is null || !(bound is null ? holder.ToDisplayString() == "System.Net.Http.HttpClient" : Key(bound) is null && bound.ContainingType.ToDisplayString()
                    is "System.Net.Http.HttpClient" or "System.Net.Http.Json.HttpClientJsonExtensions" or "System.Net.Http.HttpClientExtensions"))
                    continue;
                fixedVerb = Regex.Match(name, "^(Get|Post|Put|Patch|Delete)(Async|(String|ByteArray|Stream|FromJson|AsJson|AsXml)Async|FromJsonAsAsyncEnumerable)$").Groups[1].Value.ToUpperInvariant();
                if (fixedVerb == "")
                    continue;
                (addressAt, client) = (Argument(node, "requestUri", 0), receiver);
            }

            // Every request that the call can send, seen from the last caller of the chain.
            List<(SyntaxNode Place, List<(string? Method, string? Base, string? Address)> Sent)> Settle(List<Use> chain)
            {
                var scopes = new List<Scope?> { null };
                foreach (var use in Enumerable.Reverse(chain))
                    scopes.Add(new Scope(use, scopes[^1]));
                var scope = scopes[^1];
                stepsLeft = 500;
                var addresses = unknownAddress || addressAt is null ? [new(new Hole(""))] : Text(addressAt, scope, 0);
                // Without a method, a message is a GET.
                var methods = unknownVerb ? [new(new Hole(""))] : fixedVerb is not null ? [new(fixedVerb)] : verbAt is null ? [new("GET")] : Text(verbAt, scope, 0);
                if (methods.Count > 1 && addresses.Count > 1)
                    methods = [new(new Hole(""))]; // One condition can decide both, so not every pair exists.
                var own = new List<(string? Method, string? Base, string? Address)>();
                foreach (var address in addresses)
                {
                    List<Value> whole = [address];
                    if (!address.Text.StartsWith('\0') && !address.Text.Contains("://"))
                    {
                        // The client knows the server of an address without one.
                        var (at, by) = (client, 0);
                        for (; at is null && by <= chain.Count; by++)
                        {
                            // Someone sends a prepared message: the function that prepares it, or a caller that gets it back.
                            var made = by == 0 ? node : chain[by - 1].Call;
                            var held = (made.Parent as EqualsValueClauseSyntax)?.Parent is VariableDeclaratorSyntax declarator ? Model(made).GetDeclaredSymbol(declarator) : null;
                            at = (made.Parent is ArgumentSyntax { Parent.Parent: InvocationExpressionSyntax direct } ? [direct]
                                : held is null ? [] : made.Ancestors().OfType<MemberDeclarationSyntax>().First().DescendantNodes().OfType<InvocationExpressionSyntax>()
                                    .Where(item => item.ArgumentList.Arguments.Any(entry => SymbolEqualityComparer.Default.Equals(Model(made).GetSymbolInfo(entry.Expression).Symbol, held))))
                                .Where(item => Called(item) is "Send" or "SendAsync" && Bound(item)?.ContainingType.ToDisplayString()
                                    is "System.Net.Http.HttpClient" or "System.Net.Http.HttpMessageInvoker").Select(Receiver).FirstOrDefault(item => item is not null);
                        }
                        var (known, label) = Server(at, node, client is not null ? scope : at is null ? null : scopes[chain.Count - Math.Max(by - 1, 0)]);
                        whole = known.Count > 0 ? known.Select(start => Combine(start, address)).ToList()
                            : [new Value(new Hole(label)) + new Value("/") + address.Cut(address.Text.StartsWith('/') ? 1 : 0, address.Text.Length)];
                    }
                    foreach (var (server, path) in whole.Select(Split))
                        foreach (var method in methods)
                            own.Add((method.Settled && Verbs.Contains(method.Text.ToUpperInvariant()) ? method.Text.ToUpperInvariant() : null, server, path));
                }
                own = own.Distinct().Take(MaxValues).ToList();

                // A caller counts only when it adds fixed text to the address or the method.
                var given = methods.Concat(addresses).SelectMany(item => item.Holes).FirstOrDefault(hole => hole.Given is not null)?.Given;
                var above = new List<(SyntaxNode Place, List<(string? Method, string? Base, string? Address)> Sent)>();
                if (given is not null && chain.Count < MaxDepth)
                    foreach (var use in Callers((IMethodSymbol)given.ContainingSymbol).Where(use => chain.All(item => item.Call != use.Call)))
                        if (callersLeft-- > 0)
                            above.AddRange(Settle([.. chain, use]));
                return above.Any(entry => entry.Sent.Any(item => !own.Contains(item))) ? above : [(chain.Count > 0 ? chain[^1].Call : node, own)];
            }
            foreach (var (place, sent) in Settle([]))
                Record(place, place is InvocationExpressionSyntax { Expression: MemberAccessExpressionSyntax target } ? target.Name.SpanStart : place.SpanStart, sent);
        }
        foreach (var file in files.Values)
        {
            var ordered = file.Output.Requests.Distinct().OrderBy(item => item.Line).ThenBy(item => item.ByteColumn).ToArray();
            file.Output.Requests.Clear();
            file.Output.Requests.AddRange(ordered);
        }
    }

    /// <summary>Read the routes that code registers one by one, such as MapGet.</summary>
    public void ReadRegistrations()
    {
        foreach (var (tree, node) in nodes)
        {
            if (node is not InvocationExpressionSyntax call || tests.Contains(tree))
                continue;
            var name = Called(call);
            if (name is not ("MapGet" or "MapPost" or "MapPut" or "MapDelete" or "MapPatch" or "MapMethods" or "Map"))
                continue;
            var bound = Bound(call);
            var receiver = Receiver(call);
            if (bound is null)
            {
                // The package that made this router is missing, so its prefix is unknown.
                if (name != "Map" && receiver is not null && Model(call).GetTypeInfo(receiver).Type is null or { TypeKind: TypeKind.Error }
                    && Imports(tree, Builder) && Arguments(call)?.Arguments.Count > 1)
                    files[tree].Report("dynamic_route", call.SpanStart);
                continue;
            }
            if (bound.ContainingType.ToDisplayString() != $"{Builder}.EndpointRouteBuilderExtensions" || Key(bound) is not null)
                continue;
            var first = bound.ReducedFrom is null && bound.IsExtensionMethod && receiver is not null && bound.Parameters.Length > 0
                && Model(call).GetSymbolInfo(receiver).Symbol is INamedTypeSymbol ? 1 : 0;
            var router = first == 1 ? Argument(call, "endpoints", 0) : receiver;
            var pattern = Argument(call, "pattern", first);
            var handler = Argument(call, "handler", first + (name == "MapMethods" ? 2 : 1))
                ?? Argument(call, "requestDelegate", first + (name == "MapMethods" ? 2 : 1));
            var position = (call.Expression as MemberAccessExpressionSyntax)?.Name.SpanStart ?? call.SpanStart;
            if (router is null || pattern is null || handler is null || Damaged(call))
            {
                files[tree].Report("dynamic_route", position);
                continue;
            }
            string[] verbs = name switch { "Map" => ["ANY"], "MapMethods" => [], _ => [name[3..].ToUpperInvariant()] };
            if (name == "MapMethods")
            {
                IEnumerable<ExpressionSyntax>? listed = Bare(Argument(call, "httpMethods", first + 1)!) switch
                {
                    CollectionExpressionSyntax item when item.Elements.All(entry => entry is ExpressionElementSyntax) =>
                        item.Elements.Select(entry => ((ExpressionElementSyntax)entry).Expression),
                    ImplicitArrayCreationExpressionSyntax item => item.Initializer.Expressions,
                    ArrayCreationExpressionSyntax { Initializer: { } initial } => initial.Expressions,
                    _ => null,
                };
                stepsLeft = 500;
                verbs = listed?.Select(item => Text(item, null, 0) is [{ Settled: true } only] ? only.Text.ToUpperInvariant() : "").ToArray() ?? [""];
            }
            // The code behind a route is a named method, or a function that is written at the route.
            var code = Bare(handler);
            var info = Model(code).GetSymbolInfo(code);
            var group = info.Symbol is not null ? [info.Symbol] : info.CandidateSymbols;
            var label = code switch
            {
                AnonymousFunctionExpressionSyntax => "<anonymous>",
                MemberAccessExpressionSyntax item => item.Name.Identifier.ValueText,
                SimpleNameSyntax item => item.Identifier.ValueText,
                _ => "<expression>",
            };
            var target = code is AnonymousFunctionExpressionSyntax ? (files[tree].Output.Path, files[tree].FindIndex(code, callableOnly: true), null)
                : group is [IMethodSymbol method] && code is not InvocationExpressionSyntax ? SourceFile.Locate(method, targets, supportTrees)
                : ((string?)null, (int?)null, group.Length > 1 ? "ambiguous_compiler_target" : "dynamic_call");

            // Go up to the callers as long as a parameter decides the prefix or the path.
            void Settle(List<Use> chain)
            {
                Scope? scope = null;
                foreach (var use in Enumerable.Reverse(chain))
                    scope = new Scope(use, scope);
                stepsLeft = 500;
                foreach (var value in Join([Text(router, scope, 0), [new("/")], Text(pattern, scope, 0)]))
                {
                    var given = value.Holes.FirstOrDefault(hole => hole.Given is not null)?.Given;
                    var above = given is null || chain.Count >= MaxDepth ? []
                        : Callers((IMethodSymbol)given.ContainingSymbol).Where(use => chain.All(item => item.Call != use.Call)).ToArray();
                    if (above.Length > 0 && (callersLeft -= above.Length) > 0)
                        foreach (var use in above)
                            Settle([.. chain, use]);
                    else if (!value.Settled || verbs.Any(verb => !Verbs.Contains(verb) && verb != "ANY"))
                        files[tree].Report("dynamic_route", position);
                    else
                        foreach (var verb in verbs)
                            Add(call, position, verb, value.Text, label, handler.SpanStart, target,
                                Conditional(call) || chain.Any(use => Conditional(use.Call)));
                }
            }
            Settle([]);
        }
    }

    // One pattern that gives addresses to every controller, for example "{controller}/{action}/{id?}".
    private sealed record Pattern(string Space, CSharpCompilation Owner, string Template, Dictionary<string, string?> Defaults, string? Area,
        string? AreaSpace);

    /// <summary>Read the routes of controllers and gRPC services, after those that code registers.</summary>
    public void ReadControllers()
    {
        var patterns = new List<Pattern>();
        var prefixes = new List<(CSharpCompilation Owner, string? Prefix)>();
        var transformed = nodes.Any(item => item.Node is SimpleBaseTypeSyntax { Type: var type }
            && type.ToString().EndsWith("IOutboundParameterTransformer", StringComparison.Ordinal));
        foreach (var (tree, node) in nodes)
        {
            if (node is not InvocationExpressionSyntax call || tests.Contains(tree) || Called(call) is var name && !name.StartsWith("Map", StringComparison.Ordinal))
                continue;
            var bound = Bound(call);
            // A package of the old framework is often missing. Then the import of the file says whose method this is.
            string? space = bound is null ? null : Key(bound) is not null ? "" : bound.ContainingNamespace?.ToDisplayString();
            if (name is "MapControllers" && space == Builder)
            {
                stepsLeft = 500;
                prefixes.Add((owners[tree], Receiver(call) is { } around && Text(around, null, 0) is [{ Settled: true } only] ? only.Text : null));
                continue;
            }
            var (flavor, label, at) = name switch
            {
                "MapDefaultControllerRoute" when space == Builder => (Core, "", 0),
                "MapControllerRoute" when space == Builder => (Core, "pattern", 1),
                "MapAreaControllerRoute" when space == Builder => (Core, "pattern", 2),
                "MapRoute" when space == Builder => (Core, "template", 1),
                "MapHttpRoute" when space == WebApi || space is null && Imports(tree, WebApi) => (WebApi, "routeTemplate", 1),
                "MapRoute" when space == OldMvc || space is null && Imports(tree, OldMvc) => (OldMvc, "url", 1),
                _ => ("", "", 0),
            };
            if (flavor == "")
                continue;
            stepsLeft = 500;
            var template = label == "" ? "{controller=Home}/{action=Index}/{id?}"
                : Argument(call, label, at) is { } first && Text(first, null, 0) is [{ Settled: true } text] ? text.Text : null;
            var settled = name != "MapAreaControllerRoute" ? null
                : Argument(call, "areaName", 1) is { } area && Text(area, null, 0) is [{ Settled: true } known] ? known.Text : "\0";
            if (template is null || settled == "\0" || Damaged(call))
            {
                files[tree].Report("dynamic_route", call.SpanStart);
                continue;
            }
            // Conventional controller endpoints inherit the route group of their registration.
            if (flavor == Core)
            {
                if (Receiver(call) is not { } router || Text(router, null, 0) is not [{ Settled: true } head])
                {
                    files[tree].Report("dynamic_route", call.SpanStart);
                    continue;
                }
                template = head.Text.TrimEnd('/') + "/" + template.TrimStart('/');
            }
            var defaults = new Dictionary<string, string?>(StringComparer.OrdinalIgnoreCase);
            if (Argument(call, "defaults", settled is null ? 2 : 3) is { } given && Bare(given) is AnonymousObjectCreationExpressionSyntax values)
                foreach (var entry in values.Initializers)
                    // UrlParameter.Optional and RouteParameter.Optional only say that the part can be left out.
                    defaults[entry.NameEquals?.Name.Identifier.ValueText ?? entry.Expression.ToString()] =
                        Model(entry).GetConstantValue(entry.Expression) is { HasValue: true, Value: string value } ? value : null;
            // The class that registers an area names the area for every controller of its own namespace.
            var registration = flavor == OldMvc ? call.Ancestors().OfType<ClassDeclarationSyntax>().FirstOrDefault(item =>
                item.BaseList?.Types.Any(entry => entry.Type.ToString().EndsWith("AreaRegistration", StringComparison.Ordinal)) == true) : null;
            patterns.Add(new Pattern(flavor, owners[tree], template, defaults, settled,
                registration is null ? null : Model(call).GetDeclaredSymbol(registration)?.ContainingNamespace?.ToDisplayString()));
        }

        // An application serves its own controllers and those of the projects that it uses.
        static bool Serves(CSharpCompilation host, CSharpCompilation other) => host == other
            || host.References.OfType<CompilationReference>().Any(item => item.Compilation is CSharpCompilation used && Serves(used, other));

        foreach (var (tree, node) in nodes)
        {
            if (node is not ClassDeclarationSyntax declared || tests.Contains(tree)
                || Model(node).GetDeclaredSymbol(declared) is not { IsAbstract: false, IsGenericType: false } type
                || Key(type) != (tree.FilePath, declared.Span.Start))
                continue;
            // A gRPC service replaces the methods of the base class that the gRPC tool writes for it.
            for (var step = type.BaseType; step is not null; step = step.BaseType)
                if (step.ContainingType is { } outside && step.Name == outside.Name + "Base" && Service(outside) is { } service)
                    foreach (var method in type.GetMembers().OfType<IMethodSymbol>().Where(item => service.Methods.Contains(item.Name)))
                        if (Declared(method) is MethodDeclarationSyntax code && code.Modifiers.Any(SyntaxKind.OverrideKeyword))
                            Add(code, code.Identifier.SpanStart, "POST", $"{service.Path}/{method.Name}", method.Name, code.Identifier.SpanStart,
                                SourceFile.Locate(method, targets, supportTrees), conditional: false, ignoreCase: false);
            if (type.DeclaredAccessibility != Accessibility.Public)
                continue; // ASP.NET finds only public controllers.
            // The types of the project between the controller and the library, from the controller to its last base type.
            var line = new List<INamedTypeSymbol>();
            string? flavor = null;
            for (var step = type; step is not null && flavor is null; step = step.BaseType)
            {
                if (Declared(step) is null && Key(step) is null || step.TypeKind == TypeKind.Error)
                    flavor = Library(step, Core, node) is "Controller" or "ControllerBase" ? Core
                        : Library(step, WebApi, Declared(line[^1]) ?? node) is "ApiController" ? WebApi
                        : Library(step, OldMvc, Declared(line[^1]) ?? node) is "Controller" or "AsyncController" ? OldMvc : null;
                else
                    line.Add(step);
                if (step.TypeKind == TypeKind.Error)
                    break;
            }
            List<(string Name, AttributeSyntax Syntax)> Marks(ISymbol symbol, string space) => symbol.DeclaringSyntaxReferences
                .Where(item => files.ContainsKey(item.SyntaxTree)).SelectMany(item => item.GetSyntax() switch
                {
                    TypeDeclarationSyntax entry => entry.AttributeLists,
                    MethodDeclarationSyntax entry => entry.AttributeLists,
                    _ => default,
                }).SelectMany(item => item.Attributes).Select(item => (Name: Mark(item, space), Syntax: item))
                .Where(item => item.Name is not null).Select(item => (item.Name!, item.Syntax)).ToList();
            if (flavor is null && Marks(type, Core).Any(item => item.Name is "ApiController" or "Controller"))
                flavor = Core;
            if (flavor is null || line.SelectMany(item => Marks(item, flavor)).Any(item => item.Name == "NonController"))
                continue;

            // The fixed text of an attribute argument, null without one, or a zero character when code decides it.
            string? Settled(AttributeSyntax mark, string? named, bool positional = true)
            {
                var given = mark.ArgumentList?.Arguments.FirstOrDefault(item => item.NameEquals?.Name.Identifier.ValueText == named && named is not null)
                    ?? (positional ? mark.ArgumentList?.Arguments.FirstOrDefault(item => item.NameEquals is null) : null);
                return given is null ? null : Model(mark).GetConstantValue(given.Expression) is { HasValue: true, Value: var text } ? text as string : "\0";
            }
            bool Verb(string name) => name.StartsWith("Http", StringComparison.Ordinal) && Verbs.Contains(name[4..].ToUpperInvariant());
            IEnumerable<string> Listed(AttributeSyntax mark) => (mark.ArgumentList?.Arguments ?? default).Where(item => item.NameEquals is null)
                .SelectMany(item => item.Expression is ArrayCreationExpressionSyntax or ImplicitArrayCreationExpressionSyntax or CollectionExpressionSyntax
                    ? item.Expression.DescendantNodes().OfType<ExpressionSyntax>() : [item.Expression])
                // MVC 5 lists its verbs as HttpVerbs.Get | HttpVerbs.Post.
                .SelectMany(item => item.DescendantNodesAndSelf()).Select(item => item switch
                {
                    LiteralExpressionSyntax text => text.Token.ValueText,
                    MemberAccessExpressionSyntax member => member.Name.Identifier.ValueText,
                    _ => "",
                }).Select(item => item.ToUpperInvariant()).Where(Verbs.Contains).Distinct();

            var controller = type.Name.EndsWith("Controller", StringComparison.Ordinal) ? type.Name[..^10] : type.Name;
            // A base type counts only when the types below it name no route.
            var around = line.Select(item => Marks(item, flavor).Where(mark => mark.Name.StartsWith("Route", StringComparison.Ordinal)
                && mark.Name is not ("RoutePrefix" or "RouteArea" or "RoutePrefix*" or "RouteArea*")).ToArray()).FirstOrDefault(item => item.Length > 0) ?? [];
            var outer = around.Select(item => item.Name == "Route" ? Settled(item.Syntax, "Template") ?? "" : "\0").ToArray();
            var prefix = line.SelectMany(item => Marks(item, flavor)).Where(item => item.Name.StartsWith("RoutePrefix", StringComparison.Ordinal))
                .Select(item => item.Name == "RoutePrefix" ? Settled(item.Syntax, "Prefix") : "\0").FirstOrDefault();
            var area = line.SelectMany(item => Marks(item, flavor)).Where(item => item.Name is "Area" or "RouteArea")
                .Select(item => Settled(item.Syntax, "AreaPrefix", positional: false) ?? Settled(item.Syntax, null)).FirstOrDefault();
            var hosts = prefixes.Where(item => Serves(item.Owner, owners[tree])).ToArray();
            var bases = flavor != Core || hosts.Length == 0 ? [""] : hosts.Select(item => item.Prefix ?? "\0").Distinct().ToArray();
            var usable = patterns.Where(item => item.Space == flavor && Serves(item.Owner, owners[tree])).ToArray();
            var isApi = line.SelectMany(item => Marks(item, flavor)).Any(item => item.Name == "ApiController");

            var replaced = new HashSet<ISymbol>(SymbolEqualityComparer.Default);
            foreach (var action in line.SelectMany(item => item.GetMembers().OfType<IMethodSymbol>()))
            {
                for (var step = action.OverriddenMethod; step is not null; step = step.OverriddenMethod)
                    replaced.Add(step.OriginalDefinition);
                if (action is not { MethodKind: MethodKind.Ordinary, DeclaredAccessibility: Accessibility.Public, IsStatic: false, IsAbstract: false, IsGenericMethod: false }
                    || replaced.Contains(action.OriginalDefinition) || Declared(action) is not MethodDeclarationSyntax written)
                    continue;
                // An override of a library method, such as ToString or Dispose, is no action.
                var root = action;
                while (root.OverriddenMethod is { } next)
                    root = next;
                if (Declared(root) is null || action.Name == "Dispose")
                    continue;
                var marks = Marks(action, flavor);
                for (var step = action.OverriddenMethod; step is not null; step = step.OverriddenMethod)
                {
                    var inherited = Marks(step, flavor);
                    // Route templates follow the nearest declaration with routing attributes. Other
                    // attributes on an override must not suppress inherited NonAction or ActionName.
                    bool Routing(string name) => name is "Route" or "Route*" or "AcceptVerbs" || Verb(name);
                    if (!marks.Any(item => Routing(item.Name)))
                        marks.AddRange(inherited.Where(item => Routing(item.Name)));
                    foreach (var mark in inherited.Where(item => item.Name is "NonAction" or "ActionName"))
                        if (!marks.Any(item => item.Name == mark.Name))
                            marks.Add(mark);
                }
                if (marks.Any(item => item.Name == "NonAction"))
                    continue;
                var called = marks.Where(item => item.Name == "ActionName").Select(item => Settled(item.Syntax, "Name")).FirstOrDefault()
                    // ASP.NET Core leaves this ending out of the name of an action.
                    ?? (flavor == Core && action.Name.EndsWith("Async", StringComparison.Ordinal) ? action.Name[..^5] : action.Name);
                var position = written.Identifier.SpanStart;
                var target = SourceFile.Locate(action, targets, supportTrees);
                var silent = marks.Where(item => Verb(item.Name) && (flavor != Core || Settled(item.Syntax, "Template") is null)).Select(item => item.Name[4..].ToUpperInvariant())
                    .Concat(marks.Where(item => item.Name == "AcceptVerbs" && Settled(item.Syntax, "Route", positional: false) is null).SelectMany(item => Listed(item.Syntax)))
                    .Distinct().ToArray();
                // In Web API, a method without an attribute gets its verb from the start of its name.
                if (flavor == WebApi && silent.Length == 0)
                    silent = [Verbs.FirstOrDefault(item => action.Name.StartsWith(item, StringComparison.OrdinalIgnoreCase)) ?? "POST"];
                var any = silent.Length > 0 ? silent : ["ANY"];

                // Each attribute with a template makes its own route. The other verbs belong to [Route], or to the controller alone.
                var own = new List<(string[] Verbs, string Template)>();
                foreach (var (name, syntax) in marks)
                    if (name.EndsWith('*'))
                        own.Add((any, "\0"));
                    else if (name == "Route")
                        own.Add((any, Settled(syntax, "Template") ?? ""));
                    else if (flavor == Core && Verb(name) && Settled(syntax, "Template") is { } template)
                        own.Add(([name[4..].ToUpperInvariant()], template));
                    else if (name == "AcceptVerbs" && Settled(syntax, "Route", positional: false) is { } listed)
                        own.Add((Listed(syntax).ToArray(), listed));
                var attributed = own.Count > 0 || outer.Length > 0;
                if (attributed && silent.Length > 0 && own.Count > 0 && marks.All(item => item.Name is not ("Route" or "Route*")) && flavor == Core)
                    own.Add((silent, ""));
                if (attributed && own.Count == 0)
                    own.Add((any, flavor == Core ? "" : outer[0]));

                void Emit(string[] verbs, string template)
                {
                    // The tokens stand for names that the compiler knows. Doubled brackets are the brackets themselves.
                    var text = new StringBuilder();
                    for (var index = 0; index < template.Length; index++)
                    {
                        var token = flavor == Core && template[index] == '[' ? template[(index + 1)..].Split(']')[0] : null;
                        if (token is not null && index + 1 < template.Length && template[index + 1] == '[')
                            text.Append(template[index++]);
                        else if (flavor == Core && template[index] == ']' && index + 1 < template.Length && template[index + 1] == ']')
                            text.Append(template[index++]);
                        else if (token is null)
                            text.Append(template[index]);
                        else
                        {
                            text.Append(transformed ? "\0" : token.ToLowerInvariant() switch
                            {
                                "controller" => controller, "action" => called, "area" => area ?? "\0", _ => "\0",
                            });
                            index += token.Length + 1;
                        }
                    }
                    foreach (var verb in verbs)
                        if (text.ToString().Contains('\0'))
                            files[written.SyntaxTree].Report("dynamic_route", position);
                        else
                            Add(written, position, verb, text.ToString(), action.Name, position, target, conditional: false);
                }

                if (attributed)
                {
                    foreach (var (verbs, template) in own)
                        foreach (var start in bases)
                            if (template.StartsWith('/') || template.StartsWith("~/", StringComparison.Ordinal))
                                Emit(verbs, start + "/" + template.TrimStart('~'));
                            else if (flavor == Core)
                                foreach (var head in outer.Length > 0 ? outer : [""])
                                    Emit(verbs, $"{start}/{(head.StartsWith("~/", StringComparison.Ordinal) ? head[1..] : head)}/{template}");
                            else
                                Emit(verbs, $"{(flavor == OldMvc ? area : null)}/{prefix}/{template}");
                    continue;
                }
                var before = files[written.SyntaxTree].Output.Routes.Count;
                foreach (var pattern in isApi && flavor == Core ? [] : usable)
                {
                    var inArea = pattern.AreaSpace is null ? null : type.ContainingNamespace.ToDisplayString() is var place
                        && (place == pattern.AreaSpace || place.StartsWith(pattern.AreaSpace + ".", StringComparison.Ordinal)) ? pattern.AreaSpace : "\0";
                    var otherArea = flavor == OldMvc && pattern.AreaSpace is null && patterns.Any(item => item.AreaSpace is { } known
                        && (type.ContainingNamespace.ToDisplayString() + ".").StartsWith(known + ".", StringComparison.Ordinal));
                    if (inArea == "\0" || otherArea)
                        continue;
                    // Each part: its text, and whether an address can end before it.
                    var parts = new List<(string Text, bool Optional)>();
                    var fits = true;
                    var named = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    foreach (var part in pattern.Template.Split('/', StringSplitOptions.RemoveEmptyEntries))
                    {
                        var inner = part.StartsWith('{') && part.EndsWith('}') ? part[1..^1] : null;
                        var key = inner?.TrimStart('*').Split(':', '=', '?')[0];
                        if (key is null)
                        {
                            parts.Add((part, false));
                            continue;
                        }
                        named.Add(key);
                        var otherwise = inner!.Contains('=') ? inner[(inner.IndexOf('=') + 1)..] : pattern.Defaults.GetValueOrDefault(key);
                        var value = key.ToLowerInvariant() switch { "controller" => controller, "action" => called, "area" => area ?? "\0", _ => null };
                        if (value == "\0")
                            fits = false;
                        else if (value is not null)
                            parts.Add((value, string.Equals(value, otherwise, StringComparison.OrdinalIgnoreCase)));
                        else if (flavor == WebApi && !pattern.Template.Contains("{action", StringComparison.OrdinalIgnoreCase) && pattern.Defaults.ContainsKey(key))
                        {
                            // Web API chooses between methods of one verb by the parameters that they take.
                            if (action.Parameters.FirstOrDefault(item => string.Equals(item.Name, key, StringComparison.OrdinalIgnoreCase)) is { } taken)
                                parts.Add((taken.HasExplicitDefaultValue ? $"{{{key}?}}" : $"{{{key}}}", false));
                        }
                        else
                            parts.Add((pattern.Defaults.ContainsKey(key) && !inner.Contains('?') && !inner.Contains('=') && inner[0] != '*'
                                ? $"{{{inner}?}}" : part, false));
                    }
                    // A pattern without these names serves only the action that its defaults name.
                    bool Chosen(string key, string value) => named.Contains(key)
                        || string.Equals(pattern.Defaults.GetValueOrDefault(key), value, StringComparison.OrdinalIgnoreCase);
                    if (!fits || !Chosen("controller", controller) || !(Chosen("action", called) || flavor == WebApi && !pattern.Defaults.ContainsKey("action"))
                        || flavor == Core && pattern.Area is null && !named.Contains("area") && area is not null
                        || pattern.Area is not null && !string.Equals(pattern.Area, area, StringComparison.OrdinalIgnoreCase))
                        continue;
                    Emit(any, string.Join('/', parts.Select(item => item.Text)));
                    for (var end = parts.Count; end > 0; end--)
                        if (parts[end - 1].Optional)
                            Emit(any, string.Join('/', parts.Take(end - 1).Select(item => item.Text)));
                        else if (!parts[end - 1].Text.EndsWith("?}", StringComparison.Ordinal))
                            break;
                }
                if (files[written.SyntaxTree].Output.Routes.Count == before && !usable.Any())
                    files[written.SyntaxTree].Report("dynamic_route", position);
            }
        }
        foreach (var file in files.Values)
        {
            // Keep the order of the source, and within one place the order in which the addresses were found.
            var ordered = file.Output.Routes.OrderBy(item => item.Line).ThenBy(item => item.ByteColumn).ToArray();
            file.Output.Routes.Clear();
            file.Output.Routes.AddRange(ordered);
        }
    }
}
