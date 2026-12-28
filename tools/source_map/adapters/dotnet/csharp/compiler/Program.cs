using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Text;

return new Helper().Run();

internal sealed record InputFile(string Path, string Text);
internal sealed record GrpcService(string Name, string Path, string[] Methods);
internal sealed record ProjectInput(string Name, string[] Paths, string[] Dependencies,
    string[]? References = null, string[]? Defines = null, string[]? GlobalUsings = null,
    string[]? Friends = null, string[]? LinkedPaths = null, string[]? SupportPaths = null,
    string[]? LinkedSupportPaths = null, string[]? PrivateDependencies = null, string[]? GeneratedTypes = null,
    GrpcService[]? GrpcServices = null);
internal sealed record Request(InputFile[] Files, string[] References,
    string[]? Defines = null, string[]? GlobalUsings = null, ProjectInput[]? Projects = null,
    InputFile[]? SupportFiles = null);
internal sealed record Response(FileOutput[] Files,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] int? ProjectCount = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] int? SupportFileCount = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] int? PrivateDependencyCount = null);
internal sealed record Parameter(
    string Name, string? DeclaredType, string RefKind, bool Optional, bool IsParams);
internal sealed record Declaration(
    string Kind, string Name, int Line, int ByteColumn, string? Namespace = null,
    string? QualifiedName = null, string? Visibility = null, bool? Static = null,
    int? GenericArity = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] Parameter[]? Parameters = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? ReturnType = null,
    [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] bool? ExplicitInterface = null);
internal sealed record Member(int Owner, int MemberIndex, string Relation)
{
    [JsonPropertyName("member")]
    public int MemberIndex { get; init; } = MemberIndex;
}
internal sealed record Call(
    int? Caller, string Name, int Line, int ByteColumn, int ArgumentCount,
    string? TargetPath, int? TargetIndex, string? Reason, string Kind,
    string? Receiver, bool Conditional);
internal sealed record DiagnosticOutput(string Reason, int Line, int ByteColumn);
internal sealed record RelationOutput(string Relation, int Source, string TargetPath, int TargetIndex);
internal sealed record FileOutput(
    string Path, List<Declaration> Declarations, List<Member> Members, List<Call> Calls,
    List<RelationOutput> Relations, List<DiagnosticOutput> Diagnostics, bool ConfigurationKnown, bool SyntaxValid,
    List<RouteOutput> Routes, List<RequestOutput> Requests);

internal sealed class Helper
{
    // Never reference target assemblies as code; these metadata files come only from the trusted adapter.
    private static readonly JsonSerializerOptions InputOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
    };
    private static readonly JsonSerializerOptions OutputOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
    };

    public int Run()
    {
        try
        {
            Console.InputEncoding = new UTF8Encoding(false, true);
            Console.OutputEncoding = new UTF8Encoding(false, true);
            var request = JsonSerializer.Deserialize<Request>(Console.In.ReadToEnd(), InputOptions)
                ?? throw new ArgumentException("A request is required");
            Console.Out.Write(JsonSerializer.Serialize(Analyze(request), OutputOptions));
            return 0;
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException
            or IOException or JsonException or BadImageFormatException)
        {
            // Report a class of protocol error, not raw source, paths, or compiler message text.
            Console.Error.WriteLine($"Roslyn helper rejected the request ({error.GetType().Name}).");
            return 2;
        }
    }

    private static Response Analyze(Request request)
    {
        if (request.Files is null || request.References is null)
            throw new ArgumentException("Files and references are required");
        if (request.Projects is not null)
            return AnalyzeProjects(request, request.Projects);
        if (request.SupportFiles is not null)
            throw new ArgumentException("Compilation support files require project context");
        var defines = ValidateContext(request.Defines, dotted: false);
        var usings = ValidateContext(request.GlobalUsings, dotted: true);
        var options = CSharpParseOptions.Default.WithPreprocessorSymbols(defines);
        var files = new Dictionary<SyntaxTree, SourceFile>();
        var paths = new HashSet<string>(StringComparer.Ordinal);
        foreach (var file in request.Files)
        {
            if (file is null || !IsVirtualPath(file.Path) || file.Text is null || !paths.Add(file.Path))
                throw new ArgumentException("Invalid or duplicate virtual path");
            var tree = CSharpSyntaxTree.ParseText(
                SourceText.From(file.Text, Encoding.UTF8), options, file.Path);
            files.Add(tree, new SourceFile(tree, file, request.Defines is not null));
        }

        var references = new List<MetadataReference>();
        foreach (var reference in request.References.Distinct(StringComparer.Ordinal))
        {
            if (reference is null || !Path.IsPathFullyQualified(reference)
                || !reference.EndsWith(".dll", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Invalid SDK reference");
            references.Add(MetadataReference.CreateFromFile(reference));
        }

        // Do not attach analyzers, generators, a source resolver, or a target-project workspace.
        IEnumerable<SyntaxTree> trees = files.Keys;
        if (usings.Length > 0)
        {
            // This trusted, generated tree contributes namespace imports but is never inventoried.
            var imports = string.Join("\n", usings.Select(name => $"global using global::{name};"));
            trees = trees.Append(CSharpSyntaxTree.ParseText(imports, options));
        }
        var compilation = CSharpCompilation.Create(SourceFile.LooseAssembly, trees, references,
            new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
        var diagnostics = compilation.GetDiagnostics();
        var errorsByTree = diagnostics.Where(item =>
                item.Severity == DiagnosticSeverity.Error && item.Location.IsInSource)
            .ToLookup(item => item.Location.SourceTree);
        foreach (var (tree, file) in files)
            file.IndexDeclarations(compilation.GetSemanticModel(tree));
        var emptySupport = new HashSet<SyntaxTree>();
        foreach (var (tree, file) in files)
            file.ObserveCalls(compilation.GetSemanticModel(tree), files, errorsByTree[tree], emptySupport);
        var web = new WebReader([compilation], files, files, emptySupport, []);
        web.ReadRegistrations();
        web.ReadControllers();
        web.ReadRequests();
        return new Response(files.Values.Select(file => file.Output).ToArray());
    }

    private static Response AnalyzeProjects(Request request, ProjectInput[] projects)
    {
        if (projects.Length is < 1 or > 128)
            throw new ArgumentException("Invalid project count");
        var inputs = new Dictionary<string, InputFile>(StringComparer.Ordinal);
        var inputsFolded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var file in request.Files)
            if (file is null || !IsVirtualPath(file.Path) || file.Text is null
                || !inputsFolded.Add(file.Path) || !inputs.TryAdd(file.Path, file))
                throw new ArgumentException("Invalid or duplicate virtual path");

        // Compilation-support files stay case-folded disjoint from emitted files and never enter Response.Files.
        var supportInputs = new Dictionary<string, InputFile>(StringComparer.Ordinal);
        var supportFolded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (request.SupportFiles is not null)
        {
            foreach (var file in request.SupportFiles)
                if (file is null || !IsVirtualPath(file.Path) || file.Text is null
                    || inputsFolded.Contains(file.Path) || !supportFolded.Add(file.Path)
                    || !supportInputs.TryAdd(file.Path, file))
                    throw new ArgumentException("Invalid or duplicate compilation support path");
        }
        if (inputs.Count + supportInputs.Count > 4096)
            throw new ArgumentException("Too many input files");

        var definitions = new Dictionary<string, ProjectInput>(StringComparer.OrdinalIgnoreCase);
        var ownership = new HashSet<string>(StringComparer.Ordinal);
        var ownershipFolded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var supportOwnership = new HashSet<string>(StringComparer.Ordinal);
        var supportOwnershipFolded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var privateDependencyTotal = 0;
        foreach (var project in projects)
        {
            if (project is null || !ValidAssemblyName(project.Name) ||
                !definitions.TryAdd(project.Name, project) || project.Paths is null ||
                project.Dependencies is null || project.Dependencies.Length > 128 ||
                (project.PrivateDependencies?.Length ?? 0) > 128 ||
                project.Paths.Any(path => path is null || !inputs.ContainsKey(path)
                    || !ownershipFolded.Add(path) || !ownership.Add(path)))
                throw new ArgumentException("Invalid project or source ownership");
            foreach (var path in project.SupportPaths ?? [])
            {
                if (path is null || !supportInputs.ContainsKey(path)
                    || !supportOwnershipFolded.Add(path) || !supportOwnership.Add(path))
                    throw new ArgumentException("Invalid project compilation support path");
            }
            privateDependencyTotal += project.PrivateDependencies?.Length ?? 0;
            if (project.Paths.Length == 0 && (project.SupportPaths?.Length ?? 0) == 0
                && (project.LinkedPaths?.Length ?? 0) == 0 && (project.LinkedSupportPaths?.Length ?? 0) == 0)
                throw new ArgumentException("Project must own at least one emitted or support source");
        }
        if (ownership.Count != inputs.Count)
            throw new ArgumentException("Project context must own every approved source");
        if (supportOwnership.Count != supportInputs.Count)
            throw new ArgumentException("Project context must own every approved compilation support source");

        var files = new Dictionary<SyntaxTree, SourceFile>();
        var owners = new Dictionary<string, SourceFile>(StringComparer.Ordinal);
        var linkedTrees = new Dictionary<SyntaxTree, string>();
        var supportTrees = new HashSet<SyntaxTree>();
        var compilations = new Dictionary<string, CSharpCompilation>(StringComparer.OrdinalIgnoreCase);
        var closures = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
        var visiting = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var metadata = new Dictionary<string, PortableExecutableReference>(StringComparer.OrdinalIgnoreCase);

        // Build dependency compilations first. Export only non-private dependencies to downstream consumers.
        CSharpCompilation Build(string name)
        {
            if (compilations.TryGetValue(name, out var cached))
                return cached;
            if (!definitions.TryGetValue(name, out var project) || !visiting.Add(name))
                throw new ArgumentException("Unknown or cyclic project dependency");
            var visible = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var exportedClosure = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var direct = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var dep in project.Dependencies)
            {
                if (dep is null || !direct.Add(dep))
                    throw new ArgumentException("Invalid project dependency");
                Build(dep);
                visible.Add(dep);
                visible.UnionWith(closures[dep]);
                exportedClosure.Add(dep);
                exportedClosure.UnionWith(closures[dep]);
            }
            foreach (var dep in project.PrivateDependencies ?? [])
            {
                if (dep is null || !direct.Add(dep))
                    throw new ArgumentException("Invalid private project dependency");
                Build(dep);
                visible.Add(dep);
                visible.UnionWith(closures[dep]);
            }
            var options = CSharpParseOptions.Default.WithPreprocessorSymbols(
                ValidateContext(project.Defines ?? request.Defines, dotted: false));
            var trees = new List<SyntaxTree>();
            foreach (var path in project.Paths)
            {
                var input = inputs[path];
                var tree = CSharpSyntaxTree.ParseText(SourceText.From(input.Text, Encoding.UTF8), options, path);
                trees.Add(tree);
                var file = new SourceFile(tree, input, (project.Defines ?? request.Defines) is not null);
                files.Add(tree, file);
                owners.Add(path, file);
            }
            // MSBuild can compile an approved physical source in more than one assembly.
            var linked = new HashSet<string>(StringComparer.Ordinal);
            foreach (var path in project.LinkedPaths ?? [])
            {
                if (path is null || !inputs.TryGetValue(path, out var input)
                    || project.Paths.Contains(path, StringComparer.Ordinal) || !linked.Add(path))
                    throw new ArgumentException("Invalid linked source");
                var tree = CSharpSyntaxTree.ParseText(SourceText.From(input.Text, Encoding.UTF8), options, path);
                trees.Add(tree);
                linkedTrees.Add(tree, path);
            }
            // Support files (owned and deliberately linked) participate in compilation only and are never emitted.
            var projectSupportSet = new HashSet<string>(project.SupportPaths ?? [], StringComparer.Ordinal);
            foreach (var path in project.SupportPaths ?? [])
            {
                var input = supportInputs[path];
                var tree = CSharpSyntaxTree.ParseText(SourceText.From(input.Text, Encoding.UTF8), options, path);
                trees.Add(tree);
                supportTrees.Add(tree);
            }
            var linkedSupport = new HashSet<string>(StringComparer.Ordinal);
            foreach (var path in project.LinkedSupportPaths ?? [])
            {
                if (path is null || !supportInputs.TryGetValue(path, out var input)
                    || projectSupportSet.Contains(path) || !linkedSupport.Add(path))
                    throw new ArgumentException("Invalid linked compilation support source");
                var tree = CSharpSyntaxTree.ParseText(SourceText.From(input.Text, Encoding.UTF8), options, path);
                trees.Add(tree);
                supportTrees.Add(tree);
            }
            var usings = ValidateContext(project.GlobalUsings ?? request.GlobalUsings, dotted: true);
            var friends = project.Friends ?? [];
            if (friends.Length > 128 || friends.Any(name => !ValidAssemblyName(name)))
                throw new ArgumentException("Invalid friend assembly");
            // Generated context only contains vetted identifiers. It is never inventoried.
            var context = usings.Select(value => $"global using global::{value};")
                .Concat(friends.Select(value => $"[assembly: global::System.Runtime.CompilerServices.InternalsVisibleTo(\"{value}\")]"));
            if (usings.Length + friends.Length > 0)
                trees.Add(CSharpSyntaxTree.ParseText(string.Join("\n", context), options));

            // Code that a tool writes during a build is absent. Empty types with the same names keep the compiler from
            // choosing another type with that name. A type inside another type names its owner before the last dot.
            var generated = ValidateContext(project.GeneratedTypes, dotted: true, limit: 4096).ToHashSet(StringComparer.Ordinal);
            static string OwnerOf(string value) => value.Contains('.') ? value[..value.LastIndexOf('.')] : "";
            string Declare(string value) => $"public partial class {value[(value.LastIndexOf('.') + 1)..]} {{ "
                + string.Concat(generated.Where(item => OwnerOf(item) == value).Select(Declare)) + " }";
            if (generated.Count > 0)
                trees.Add(CSharpSyntaxTree.ParseText(string.Join("\n", generated.Where(item => !generated.Contains(OwnerOf(item)))
                    .Select(item => OwnerOf(item) is { Length: > 0 } space ? $"namespace {space} {{ {Declare(item)} }}" : Declare(item))),
                    options, SourceFile.GeneratedPath));

            var paths = project.References ?? request.References;
            // A framework has about 350 files, and a project can add several hundred packages.
            if (paths.Length > 1024)
                throw new ArgumentException("Too many metadata references");
            var refs = new List<MetadataReference>();
            foreach (var path in paths.Distinct(StringComparer.OrdinalIgnoreCase))
            {
                if (path is null || !Path.IsPathFullyQualified(path) ||
                    !path.EndsWith(".dll", StringComparison.OrdinalIgnoreCase))
                    throw new ArgumentException("Invalid metadata reference");
                if (!metadata.TryGetValue(path, out var reference))
                    metadata[path] = reference = MetadataReference.CreateFromFile(path);
                refs.Add(reference);
            }
            refs.AddRange(visible.Order(StringComparer.OrdinalIgnoreCase)
                .Select(dep => compilations[dep].ToMetadataReference()));
            var compilation = CSharpCompilation.Create(project.Name, trees, refs,
                new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
            visiting.Remove(name);
            closures[name] = exportedClosure;
            compilations[name] = compilation;
            return compilation;
        }

        foreach (var name in definitions.Keys)
            Build(name);
        // Index all declarations before binding a caller in any referring project.
        foreach (var compilation in compilations.Values)
            foreach (var tree in compilation.SyntaxTrees)
                if (files.TryGetValue(tree, out var file))
                    file.IndexDeclarations(compilation.GetSemanticModel(tree));
        // Map any linked declaration to its single physical-source graph entry.
        var targets = new Dictionary<SyntaxTree, SourceFile>(files);
        foreach (var (tree, path) in linkedTrees)
            targets.Add(tree, owners[path]);
        foreach (var compilation in compilations.Values)
        {
            var errors = compilation.GetDiagnostics().Where(item =>
                item.Severity == DiagnosticSeverity.Error && item.Location.IsInSource)
                .ToLookup(item => item.Location.SourceTree);
            foreach (var tree in compilation.SyntaxTrees)
                if (files.TryGetValue(tree, out var file))
                    file.ObserveCalls(compilation.GetSemanticModel(tree), targets, errors[tree], supportTrees);
        }
        var remote = projects.SelectMany(project => project.GrpcServices ?? []).ToArray();
        ValidateContext(remote.SelectMany(item => item.Methods.Append(item.Name).Append(item.Path)).Distinct().ToArray(), dotted: true, limit: 4096);
        var web = new WebReader(compilations.Values, files, targets, supportTrees, remote);
        web.ReadRegistrations();
        web.ReadControllers();
        web.ReadRequests();
        return new Response(
            files.Values.Select(file => file.Output).ToArray(),
            projects.Length,
            request.SupportFiles is not null ? supportInputs.Count : null,
            privateDependencyTotal > 0 ? privateDependencyTotal : null);
    }

    private static bool ValidAssemblyName(string? name) =>
        name is { Length: > 0 and <= 128 } && char.IsAsciiLetterOrDigit(name[0])
        && name.All(ch => char.IsAsciiLetterOrDigit(ch) || ch is '.' or '_' or '-');

    private static string[] ValidateContext(string[]? entries, bool dotted, int limit = 256)
    {
        if (entries is null)
            return [];
        if (entries.Length > limit || entries.Any(name => !ValidContextEntry(name, dotted)))
            throw new ArgumentException("Invalid compilation context");
        return entries.Distinct(StringComparer.Ordinal).ToArray();
    }

    private static bool ValidContextEntry(string? name, bool dotted)
    {
        if (name is null || name.Length is < 1 or > 256)
            return false;
        var parts = dotted ? name.Split('.') : [name];
        return parts.All(part => part.Length > 0
            && (part[0] == '_' || char.IsAsciiLetter(part[0]))
            && part.All(ch => ch == '_' || char.IsAsciiLetterOrDigit(ch))
            && SyntaxFacts.GetKeywordKind(part) == SyntaxKind.None);
    }

    private static bool IsVirtualPath(string? path) => !string.IsNullOrEmpty(path)
        && path.EndsWith(".cs", StringComparison.OrdinalIgnoreCase)
        && !path.Contains(':') && !path.Contains('\\') && !path.Contains('\0')
        && path.Split('/').All(segment => segment is not ("" or "." or ".."));
}

internal sealed class SourceFile
{
    private readonly SyntaxTree tree;
    private readonly string source;
    private readonly SyntaxNode[] nodes;
    private readonly Microsoft.CodeAnalysis.Diagnostic[] syntaxErrors;
    private readonly Dictionary<(int Position, int Kind), int> declarationIndexes = new();
    private readonly HashSet<int> callableIndexes = [];
    private readonly List<Call> calls = [];
    private readonly List<DiagnosticOutput> diagnostics = [];
    private readonly bool unknownConfiguration;
    public FileOutput Output { get; }
    public SemanticModel? Model { get; private set; }
    // Not a virtual path, so it never names an approved file.
    public const string GeneratedPath = "<generated>";
    // The name of the one compilation that holds all files when no project context is given.
    public const string LooseAssembly = "KnowledgeBaseAnalysis";

    // Namespace-qualified compiler spellings are independent of source using/alias text.
    private static readonly SymbolDisplayFormat QualifiedTypeFormat = SymbolDisplayFormat.FullyQualifiedFormat
        .WithGlobalNamespaceStyle(SymbolDisplayGlobalNamespaceStyle.Omitted)
        .WithMiscellaneousOptions(SymbolDisplayMiscellaneousOptions.EscapeKeywordIdentifiers);

    public SourceFile(SyntaxTree tree, InputFile file, bool explicitDefines)
    {
        this.tree = tree;
        source = file.Text;
        var root = tree.GetRoot();
        nodes = root.DescendantNodes().ToArray();
        syntaxErrors = tree.GetDiagnostics().Where(item => item.Severity == DiagnosticSeverity.Error).ToArray();
        // A supplied empty symbol list is a real configuration, unlike an omitted list.
        if (!explicitDefines)
        {
            var directives = root.DescendantTrivia(descendIntoTrivia: true)
                .Where(trivia => trivia.IsKind(SyntaxKind.IfDirectiveTrivia)).ToArray();
            unknownConfiguration = directives.Length > 0;
            foreach (var directive in directives)
                Report("unknown_build_configuration", directive.SpanStart);
        }
        Output = new FileOutput(file.Path, [], [], calls, [], diagnostics, !unknownConfiguration, syntaxErrors.Length == 0, [], []);
    }

    public void IndexDeclarations(SemanticModel model)
    {
        // Index all source declarations before linking calls across files.
        foreach (var node in nodes)
        {
            if (Describe(node) is not { } description || description.Token.IsMissing
                || SafeText(description.Label) is not { } label)
                continue;
            var (kind, token, _, callable) = description;
            var index = Output.Declarations.Count;
            declarationIndexes.Add(Key(node), index);
            if (callable)
                callableIndexes.Add(index);
            var position = token.RawKind == 0 ? node.SpanStart : token.SpanStart;
            var (line, column) = Position(position);
            var symbol = model.GetDeclaredSymbol(node);
            var ns = symbol?.ContainingNamespace;
            var type = symbol as INamedTypeSymbol;
            var method = symbol as IMethodSymbol;
            Output.Declarations.Add(new Declaration(kind, label, line, column,
                ns is null || ns.IsGlobalNamespace ? null : SafeText(ns.ToDisplayString()),
                type is null ? null : SafeText(type.ToDisplayString()), Visibility(symbol?.DeclaredAccessibility),
                symbol?.IsStatic, method?.Arity ?? type?.Arity,
                method?.Parameters.Select(ParameterOf).ToArray(), QualifiedType(method?.ReturnType),
                method is null ? null : method.ExplicitInterfaceImplementations.Length > 0));

            var owner = FindIndex(node.Parent, callableOnly: false);
            if (owner is not null)
            {
                var relation = kind is "method" or "constructor" ? "method"
                    : kind is "local_function" or "lambda" ? "declares_local" : "defines";
                Output.Members.Add(new Member(owner.Value, index, relation));
            }
        }
    }

    public void ObserveCalls(SemanticModel model, Dictionary<SyntaxTree, SourceFile> files,
        IEnumerable<Microsoft.CodeAnalysis.Diagnostic> errors, HashSet<SyntaxTree> supportTrees)
    {
        Model = model;
        foreach (var error in syntaxErrors)
            Report("syntax_error", error.Location.SourceSpan.Start);
        var semanticErrors = errors.Select(error => error.Location.SourceSpan).ToArray();

        void Relate(string relation, (string? Path, int? Index, string? Reason) source, (string? Path, int? Index, string? Reason) target)
        {
            if (source.Path is null || target.Path is null || source == target)
                return;
            // The source can be a method of a base type in another file. Types that share it repeat the pair.
            var home = files.Values.First(item => item.Output.Path == source.Path).Output.Relations;
            var entry = new RelationOutput(relation, source.Index!.Value, target.Path, target.Index!.Value);
            if (!home.Contains(entry))
                home.Add(entry);
        }

        foreach (var node in nodes)
        {
            if (node is TypeDeclarationSyntax declared and not InterfaceDeclarationSyntax && !unknownConfiguration
                && model.GetDeclaredSymbol(declared) is { } type)
            {
                // Several parts can declare one type. The part that names the base type shows the relation.
                var bases = declared.BaseList?.Types.Select(item => model.GetTypeInfo(item.Type).Type)
                    .OfType<INamedTypeSymbol>().ToArray() ?? [];
                foreach (var contract in bases.SelectMany(item => item.TypeKind == TypeKind.Interface
                    ? item.AllInterfaces.Prepend(item) : item.AllInterfaces).Distinct<INamedTypeSymbol>(SymbolEqualityComparer.Default))
                {
                    var parts = contract.OriginalDefinition.DeclaringSyntaxReferences;
                    if (parts.Length != 1 || !files.TryGetValue(parts[0].SyntaxTree, out var place) || place.unknownConfiguration
                        || !place.declarationIndexes.TryGetValue(Key(parts[0].GetSyntax()), out var contractIndex))
                        continue;
                    Relate("implements", (Output.Path, declarationIndexes[Key(node)], null), (place.Output.Path, contractIndex, null));
                    foreach (var wanted in contract.GetMembers().OfType<IMethodSymbol>().Where(item => item.MethodKind == MethodKind.Ordinary))
                        if (type.FindImplementationForInterfaceMember(wanted) is IMethodSymbol found)
                            Relate("implements", Locate(found, files, supportTrees), Locate(wanted, files, supportTrees));
                }
                foreach (var method in declared.Members.OfType<MethodDeclarationSyntax>())
                    if (model.GetDeclaredSymbol(method) is { OverriddenMethod: { } replaced } own)
                        Relate("overrides", Locate(own, files, supportTrees), Locate(replaced, files, supportTrees));
            }
            if (node is SimpleNameSyntax passed && !unknownConfiguration)
            {
                // A method that is named without a call is given to other code, such as a route table or an event.
                var member = passed.Parent as MemberAccessExpressionSyntax;
                ExpressionSyntax value = member?.Name == passed ? member : passed;
                if (value.Parent is InvocationExpressionSyntax called && called.Expression == value
                    || value.Parent is MemberAccessExpressionSyntax or MemberBindingExpressionSyntax or TypeSyntax
                    || value.Parent is AssignmentExpressionSyntax { RawKind: (int)SyntaxKind.SubtractAssignmentExpression }
                    || value.Ancestors().OfType<InvocationExpressionSyntax>().Any(item =>
                        item.Expression is IdentifierNameSyntax { Identifier.ValueText: "nameof" }))
                    continue;
                var named = model.GetSymbolInfo(passed);
                // One method in the group is the only one that the name can mean, even if its use does not compile.
                var group = named.Symbol is not null ? [named.Symbol] : named.CandidateSymbols;
                var methods = group.OfType<IMethodSymbol>().Where(item => item.MethodKind is MethodKind.Ordinary
                    or MethodKind.LocalFunction or MethodKind.ReducedExtension).ToArray();
                var located = methods.Select(item => Locate(item, files, supportTrees)).ToArray();
                // Methods of a library are left out, because the map cannot show them.
                if (methods.Length != group.Length || !located.Any(item => item.Index is not null))
                    continue;
                var (nameLine, nameColumn) = Position(passed.SpanStart);
                var (path, index, why) = located.Length == 1 ? located[0] : (null, null, "ambiguous_compiler_target");
                calls.Add(new Call(FindIndex(passed.Parent, callableOnly: true), SafeText(passed.Identifier.ValueText) ?? "<expression>",
                    nameLine, nameColumn, 0, path, index, why, "method_reference",
                    value == member ? SafeText(member.Expression.ToString()) : null, false));
            }
            if (CallInfo(node) is not { } info)
                continue;
            var (name, receiver, kind, argumentCount, conditional) = info;
            var symbolInfo = model.GetSymbolInfo(node);
            // Without a method of that name, this is the nameof of the language, which calls nothing.
            if (name == "nameof" && symbolInfo.Symbol is null && symbolInfo.CandidateSymbols.IsEmpty)
                continue;
            var (line, byteColumn) = Position(node.SpanStart);
            // A base type with arguments stands outside every method, so the type itself makes the call.
            var caller = FindIndex(node.Parent, callableOnly: node is not PrimaryConstructorBaseTypeSyntax);
            var conditionalBranch = node.Ancestors().OfType<ConditionalAccessExpressionSyntax>()
                .Any(ancestor => ancestor.WhenNotNull.Span.Contains(node.Span));
            var (targetPath, targetIndex, reason) = unknownConfiguration
                ? (null, null, "unknown_build_configuration")
                : ResolveTarget(node, symbolInfo, model, files, supportTrees);
            // Only an error in the called name or in its arguments can make this binding wrong. An error in an earlier
            // call of the chain, in an object initializer or in the body of a passed lambda cannot.
            var start = node is not InvocationExpressionSyntax { Expression: var callee } ? node.SpanStart : callee switch
            {
                MemberAccessExpressionSyntax member => member.Name.SpanStart,
                MemberBindingExpressionSyntax member => member.Name.SpanStart,
                _ => callee.SpanStart,
            };
            var arguments = node.ChildNodes().OfType<ArgumentListSyntax>().FirstOrDefault();
            var end = arguments?.Span.End ?? (node as ObjectCreationExpressionSyntax)?.Type.Span.End ?? node.Span.End;
            var bodies = arguments?.DescendantNodes().OfType<AnonymousFunctionExpressionSyntax>()
                .Select(item => item.Body.Span).ToArray() ?? [];
            if (reason is null && semanticErrors.Any(span => span.OverlapsWith(TextSpan.FromBounds(start, end))
                && !bodies.Any(body => body.Contains(span))))
                (targetPath, targetIndex, reason) = (null, null, "call_has_compilation_error");
            calls.Add(new Call(caller, SafeText(name) ?? "<expression>", line, byteColumn, argumentCount,
                targetPath, targetIndex, reason, kind, SafeText(receiver),
                conditional || conditionalBranch));
        }
    }

    private static string? Visibility(Accessibility? access) => access switch
    {
        Accessibility.Public => "public",
        Accessibility.Protected => "protected",
        Accessibility.ProtectedOrInternal => "protected_internal",
        Accessibility.ProtectedAndInternal => "private_protected",
        Accessibility.Internal => "internal",
        Accessibility.Private => "private",
        _ => null,
    };

    private static string? QualifiedType(ITypeSymbol? type) => type is null || type.TypeKind == TypeKind.Error
        ? null : SafeText(type.ToDisplayString(QualifiedTypeFormat));

    private static Parameter ParameterOf(IParameterSymbol parameter) => new(
        SafeText(parameter.Name) ?? "<parameter>", QualifiedType(parameter.Type),
        parameter.RefKind switch
        {
            RefKind.Ref => "ref",
            RefKind.Out => "out",
            RefKind.In => "in",
            RefKind.RefReadOnlyParameter => "ref_readonly",
            _ => "none",
        }, parameter.IsOptional, parameter.IsParams);

    private static (string? Path, int? Index, string? Reason) ResolveTarget(SyntaxNode node, SymbolInfo info,
        SemanticModel model, Dictionary<SyntaxTree, SourceFile> files, HashSet<SyntaxTree> supportTrees)
    {
        if (info.Symbol is not IMethodSymbol selected)
        {
            // Look at what the binding depends on: the object, the created type and the arguments.
            var receiver = (node as InvocationExpressionSyntax)?.Expression switch
            {
                MemberAccessExpressionSyntax member => member.Expression,
                MemberBindingExpressionSyntax => node.Ancestors().OfType<ConditionalAccessExpressionSyntax>()
                    .FirstOrDefault()?.Expression,
                _ => null,
            };
            var inputs = new List<ITypeSymbol?> { receiver is null ? null : model.GetTypeInfo(receiver).Type };
            // Without an object, the member can come from a base type of the class around the call.
            if (node is InvocationExpressionSyntax && receiver is null)
                inputs.Add(model.GetEnclosingSymbol(node.SpanStart)?.ContainingType);
            if (node is BaseObjectCreationExpressionSyntax)
                inputs.Add(model.GetTypeInfo(node).Type);
            if (node.ChildNodes().OfType<ArgumentListSyntax>().FirstOrDefault() is { } list)
                inputs.AddRange(list.Arguments.Select(item => model.GetTypeInfo(item.Expression).Type));
            var visited = new HashSet<ITypeSymbol>(SymbolEqualityComparer.Default);
            return (null, null, info.CandidateReason == CandidateReason.LateBound
                    || inputs[0]?.TypeKind == TypeKind.Dynamic ? "dynamic_call"
                : inputs.Any(type => DependsOnUnknownType(type, visited)) ? "missing_type_information"
                : info.CandidateSymbols.Length > 1 ? "ambiguous_compiler_target"
                : info.CandidateSymbols.Length == 1 ? "inapplicable_compiler_candidate"
                : "no_compiler_target");
        }
        return Locate(selected, files, supportTrees);
    }

    internal static (string? Path, int? Index, string? Reason) Locate(IMethodSymbol selected,
        Dictionary<SyntaxTree, SourceFile> files, HashSet<SyntaxTree> supportTrees)
    {
        // The variable that holds a delegate does not say which method it was given.
        if (selected.MethodKind == MethodKind.DelegateInvoke)
            return (null, null, "dynamic_call");
        var symbol = (selected.ReducedFrom ?? selected).OriginalDefinition;
        var declarations = symbol.DeclaringSyntaxReferences;
        if (declarations.Length == 0)
        {
            if (symbol.ContainingType is not { DeclaringSyntaxReferences.Length: > 0 } owner)
                return (null, null, "external_metadata_target");
            if (owner.DeclaringSyntaxReferences.All(d => supportTrees.Contains(d.SyntaxTree)))
                return (null, null, "outside_output_scope");
            if (symbol.MethodKind != MethodKind.Constructor)
                return (null, null, "implicit_member");
            // Nobody wrote this constructor, so the type is the place that shows what the call creates.
            declarations = owner.DeclaringSyntaxReferences;
            // A project can add its own part to a generated type. Only that part is in the repository.
            if (declarations.Any(d => d.SyntaxTree.FilePath != GeneratedPath))
                declarations = declarations.RemoveAll(d => d.SyntaxTree.FilePath == GeneratedPath);
        }
        if (declarations.All(d => supportTrees.Contains(d.SyntaxTree)))
            return (null, null, "outside_output_scope");
        if (declarations.Length != 1)
            return (null, null, "multiple_source_declarations");
        var reference = declarations[0];
        if (!files.TryGetValue(reference.SyntaxTree, out var file))
            return (null, null, "outside_supplied_trees");
        if (file.unknownConfiguration)
            return (null, null, "unknown_build_configuration");
        var declaration = reference.GetSyntax();
        // A primary constructor is declared by its type. So is what the compiler adds to a record, which nobody wrote.
        if (declaration is TypeDeclarationSyntax && symbol.MethodKind != MethodKind.Constructor)
            return (null, null, "implicit_member");
        if (!file.declarationIndexes.TryGetValue(Key(declaration), out var index)
            || !file.callableIndexes.Contains(index) && declaration is not TypeDeclarationSyntax)
            return (null, null, "target_declaration_not_indexed");
        return (file.Output.Path, index, null);
    }

    private static bool DependsOnUnknownType(ITypeSymbol? type, HashSet<ITypeSymbol> visited)
    {
        // A type can name itself in its base type, as in class A : B<A>.
        if (type is null || !visited.Add(type))
            return false;
        // The members of a generated type are not known, only its name is.
        if (type.TypeKind == TypeKind.Error
            || type.DeclaringSyntaxReferences.Any(d => d.SyntaxTree.FilePath == GeneratedPath))
            return true;
        if (type is IArrayTypeSymbol array)
            return DependsOnUnknownType(array.ElementType, visited);
        // A member of an interface can come from any interface that it extends.
        return DependsOnUnknownType(type.BaseType, visited)
            || type.TypeKind == TypeKind.Interface && type.Interfaces.Any(item => DependsOnUnknownType(item, visited))
            || type is INamedTypeSymbol named && named.TypeArguments.Any(item => DependsOnUnknownType(item, visited));
    }

    internal int? FindIndex(SyntaxNode? node, bool callableOnly)
    {
        // Parent traversal naturally keeps local functions and lambdas separate.
        while (node is not null)
        {
            if (declarationIndexes.TryGetValue(Key(node), out var index)
                && (!callableOnly || callableIndexes.Contains(index)))
                return index;
            node = node.Parent;
        }
        return null;
    }

    private static (int, int) Key(SyntaxNode node) => (node.SpanStart, node.RawKind);

    internal (int Line, int ByteColumn) Position(int offset)
    {
        var line = tree.GetText().Lines.GetLineFromPosition(offset);
        return (line.LineNumber + 1, Encoding.UTF8.GetByteCount(source.AsSpan(line.Start, offset - line.Start)) + 1);
    }

    // Wire labels are bounded and single-line; multiline receiver text is optional.
    internal static string? SafeText(string? value) =>
        value is { Length: > 0 and <= 4096 }
        && !value.Any(ch => char.IsControl(ch) || ch is '\u2028' or '\u2029') ? value : null;

    internal void Report(string reason, int offset)
    {
        var (line, column) = Position(offset);
        diagnostics.Add(new DiagnosticOutput(reason, line, column));
    }

    private static (string Kind, SyntaxToken Token, string Label, bool Callable)? Describe(SyntaxNode node)
    {
        static (string, SyntaxToken, string, bool) Named(string kind, SyntaxToken token, bool callable = false)
            => (kind, token, token.ValueText, callable);
        return node switch
        {
            ClassDeclarationSyntax item => Named("class", item.Identifier),
            StructDeclarationSyntax item => Named("struct", item.Identifier),
            RecordDeclarationSyntax item => Named("record", item.Identifier),
            InterfaceDeclarationSyntax item => Named("interface", item.Identifier),
            EnumDeclarationSyntax item => Named("enum", item.Identifier),
            EnumMemberDeclarationSyntax item => Named("enum_member", item.Identifier),
            DelegateDeclarationSyntax item => Named("delegate", item.Identifier),
            MethodDeclarationSyntax item => Named("method", item.Identifier, true),
            LocalFunctionStatementSyntax item => Named("local_function", item.Identifier, true),
            ConstructorDeclarationSyntax item => Named("constructor", item.Identifier, true),
            DestructorDeclarationSyntax item => Named("destructor", item.Identifier, true),
            PropertyDeclarationSyntax item => Named("property", item.Identifier),
            IndexerDeclarationSyntax item => ("property", item.ThisKeyword, "this", false),
            AccessorDeclarationSyntax item => Named("accessor", item.Keyword, true),
            EventDeclarationSyntax item => Named("event", item.Identifier),
            OperatorDeclarationSyntax item => Named("operator", item.OperatorToken, true),
            ConversionOperatorDeclarationSyntax item => Named("operator", item.ImplicitOrExplicitKeyword, true),
            VariableDeclaratorSyntax item when item.Parent?.Parent is FieldDeclarationSyntax
                => Named("field", item.Identifier),
            VariableDeclaratorSyntax item when item.Parent?.Parent is EventFieldDeclarationSyntax
                => Named("event", item.Identifier),
            AnonymousFunctionExpressionSyntax => ("lambda", default, "<anonymous>", true),
            _ => null,
        };
    }

    private static (string Name, string? Receiver, string Kind, int ArgumentCount, bool Conditional)?
        CallInfo(SyntaxNode node)
    {
        return node switch
        {
            InvocationExpressionSyntax item => item.Expression switch
            {
                MemberAccessExpressionSyntax member => (member.Name.Identifier.ValueText,
                    member.Expression.ToString(), "invocation", item.ArgumentList.Arguments.Count, false),
                MemberBindingExpressionSyntax member => (member.Name.Identifier.ValueText,
                    item.Ancestors().OfType<ConditionalAccessExpressionSyntax>().FirstOrDefault()?.Expression.ToString(),
                    "invocation", item.ArgumentList.Arguments.Count, true),
                SimpleNameSyntax name => (name.Identifier.ValueText, null, "invocation",
                    item.ArgumentList.Arguments.Count, false),
                _ => ("<expression>", null, "invocation", item.ArgumentList.Arguments.Count, false),
            },
            ObjectCreationExpressionSyntax item => (item.Type.ToString(), null,
                "constructor", item.ArgumentList?.Arguments.Count ?? 0, false),
            ImplicitObjectCreationExpressionSyntax item => ("new", null,
                "constructor", item.ArgumentList.Arguments.Count, false),
            ConstructorInitializerSyntax item => (item.ThisOrBaseKeyword.ValueText, null,
                "constructor", item.ArgumentList.Arguments.Count, false),
            PrimaryConstructorBaseTypeSyntax item => ("base", null,
                "constructor", item.ArgumentList.Arguments.Count, false),
            _ => null,
        };
    }
}
