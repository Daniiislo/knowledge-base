// Command helper type-checks approved Go sources from standard input and writes source-map facts.
//
// It never runs, builds or loads the inspected project from disk. Standard library source comes from the
// trusted Go installation. Every other missing package becomes an empty package, so type errors are expected.
package main

import (
	"encoding/json"
	"go/ast"
	"go/build"
	"go/importer"
	"go/parser"
	"go/scanner"
	"go/token"
	"go/types"
	"io"
	"maps"
	"os"
	"path"
	"slices"
	"sort"
	"strconv"
	"strings"
	"unicode"
)

// fileFacts uses compact rows; the Python adapter names and validates each column.
type fileFacts struct {
	Declarations [][]any `json:"declarations"`
	Members      [][]any `json:"members"`
	Imports      [][]any `json:"imports"`
	Packages     [][]any `json:"packages"`
	Sites        [][]any `json:"sites"`
	Relations    [][]any `json:"relations"`
	Routes       [][]any `json:"routes"`
	Requests     [][]any `json:"requests"`
	Diagnostics  [][]any `json:"diagnostics"`
}

type source struct {
	syntax *ast.File
	facts  *fileFacts
}

// unit is the set of files that share a folder and a package name.
type unit struct {
	module     *module
	importPath string
	name       string
	files      []*source
	tests      []*source
	checked    *types.Package
	info       *types.Info
	checking   bool
}

// module resolves imports for one go.mod. Two modules may declare the same path without sharing packages.
type module struct {
	root     string
	path     string
	label    string
	fset     *token.FileSet
	standard types.Importer
	units    map[string][]*unit // All approved units by folder, including other modules.
	empty    map[string]*types.Package
}

// local finds the approved package for an import path. inside reports that the path belongs to this module,
// even when its folder was not approved or starts a nested module.
func (m *module) local(importPath string) (found *unit, inside bool) {
	if m.path == "" || importPath != m.path && !strings.HasPrefix(importPath, m.path+"/") {
		return nil, false
	}
	folder := strings.TrimPrefix(path.Join(m.root, strings.TrimPrefix(importPath, m.path)), "/")
	for _, candidate := range m.units[folder] {
		if candidate.module != m || len(candidate.files) == 0 {
			continue
		}
		if found != nil {
			return nil, true // Two packages in one folder are ambiguous.
		}
		found = candidate
	}
	return found, true
}

// check type-checks a set of files and ignores errors, because third-party packages are always missing.
func (m *module) check(importPath string, files []*source) (*types.Package, *types.Info) {
	syntax := make([]*ast.File, len(files))
	for i, file := range files {
		syntax[i] = file.syntax
	}
	info := &types.Info{Types: map[ast.Expr]types.TypeAndValue{}, Defs: map[*ast.Ident]types.Object{},
		Uses: map[*ast.Ident]types.Object{}}
	config := types.Config{Importer: m, Error: func(error) {}}
	checked, _ := config.Check(importPath, m.fset, syntax, info)
	return checked, info
}

// load checks the production files of a package once. They never see a test declaration.
func (u *unit) load() *types.Package {
	if u.checked == nil {
		u.checking = true
		u.checked, u.info = u.module.check(u.importPath, u.files)
		u.checking = false
	}
	return u.checked
}

// missing returns the stand-in for a package whose source is not available.
func (m *module) missing(importPath string) *types.Package {
	if m.empty[importPath] == nil {
		// The real name is unknown without the source. A version suffix is never the package name.
		name := path.Base(importPath)
		if len(name) > 1 && name[0] == 'v' && strings.Trim(name[1:], "0123456789") == "" {
			name = path.Base(path.Dir(importPath))
		}
		name, _, _ = strings.Cut(strings.TrimPrefix(name, "go-"), ".")
		m.empty[importPath] = types.NewPackage(importPath, strings.ReplaceAll(name, "-", "_"))
		m.empty[importPath].MarkComplete()
	}
	return m.empty[importPath]
}

// Import implements types.Importer. It always succeeds, so one missing dependency cannot hide other calls.
func (m *module) Import(importPath string) (*types.Package, error) {
	found, inside := m.local(importPath)
	if found != nil && !found.checking {
		return found.load(), nil
	}
	// A module path may lack a dot, like a standard package, so ask the module first.
	if first, _, _ := strings.Cut(importPath, "/"); !inside && !strings.Contains(first, ".") {
		if standard, err := m.standard.Import(importPath); err == nil {
			return standard, nil
		}
	}
	return m.missing(importPath), nil
}

func main() {
	var approved struct {
		Files map[string]string `json:"files"`
		Tags  []string          `json:"tags"`
	}
	if err := json.NewDecoder(os.Stdin).Decode(&approved); err != nil {
		os.Exit(1)
	}
	names := make([]string, 0, len(approved.Files))
	result := map[string]*fileFacts{}
	for name := range approved.Files {
		names = append(names, name)
		result[name] = &fileFacts{[][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}}
	}
	sort.Strings(names)

	fset := token.NewFileSet()
	units := map[string][]*unit{}
	// The environment selects the platform, so the standard library and the approved files agree on it.
	standard := importer.ForCompiler(fset, "source", nil)
	platform := build.Default
	platform.BuildTags = approved.Tags
	platform.JoinPath = path.Join
	platform.OpenFile = func(name string) (io.ReadCloser, error) {
		return io.NopCloser(strings.NewReader(approved.Files[name])), nil
	}
	newModule := func(root, modulePath string) *module {
		return &module{root: root, path: modulePath, fset: fset, standard: standard, units: units,
			empty: map[string]*types.Package{}}
	}
	// Ignore //line comments, which could point outside the approved file.
	position := func(pos token.Pos) (line, column int) {
		at := fset.PositionFor(pos, false)
		return at.Line, at.Column
	}

	// A damaged file can hold any string as a path. The adapter refuses the whole scan for a name it cannot show.
	usable := func(name string) bool {
		return name != "" && len(name) <= 1024 &&
			!strings.ContainsFunc(name, func(r rune) bool { return !unicode.IsPrint(r) })
	}

	// Read module files first: a source file belongs to the nearest go.mod above it.
	modules := map[string]*module{}
	declared := map[string]int{}
	for _, name := range names {
		if !strings.HasSuffix(strings.ToLower(name), ".mod") {
			continue
		}
		facts := result[name]
		if path.Base(name) != "go.mod" {
			facts.Diagnostics = append(facts.Diagnostics, []any{"unsupported_module_file", 1, 1})
			continue
		}
		for i, line := range strings.Split(approved.Files[name], "\n") {
			line, _, _ = strings.Cut(line, "//")
			fields := strings.Fields(line)
			if len(fields) != 2 || fields[0] != "module" {
				continue
			}
			modulePath := fields[1]
			if unquoted, err := strconv.Unquote(modulePath); err == nil {
				modulePath = unquoted
			}
			if !usable(modulePath) {
				continue
			}
			root := strings.TrimSuffix(strings.TrimSuffix(name, "go.mod"), "/")
			modules[root] = newModule(root, modulePath)
			declared[modulePath]++
			facts.Declarations = append(facts.Declarations, []any{"module", modulePath, modulePath, i + 1})
			break
		}
		if len(facts.Declarations) == 0 {
			facts.Diagnostics = append(facts.Diagnostics, []any{"module_context_missing", 1, 1})
		}
	}
	for root, entry := range modules {
		if declared[entry.path] > 1 {
			// Namespaces are shared by name, so equal module paths need their folder to stay apart.
			entry.label = " [" + path.Clean(root) + "]"
		}
	}

	// Record declarations for every file before checking, so a call can point to any approved file.
	type declaration struct {
		file  string
		index int
	}
	declarations := map[token.Pos]declaration{}
	functions := map[token.Pos]function{} // Production functions that a route can pass its router to.
	damaged := map[token.Pos]bool{}       // Types and method signatures that contain a syntax error.
	for _, name := range names {
		if !strings.HasSuffix(strings.ToLower(name), ".go") {
			continue
		}
		facts := result[name]
		folder, base := path.Split(name)
		folder = strings.TrimSuffix(folder, "/")
		// Without AllErrors, the parser drops the whole file after ten errors.
		syntax, err := parser.ParseFile(fset, name, approved.Files[name], parser.SkipObjectResolution|parser.AllErrors)
		broken := []int{} // Byte offset of each syntax error.
		if err != nil {
			line, column := 1, 1
			if list, ok := err.(scanner.ErrorList); ok && len(list) > 0 {
				// A //line comment changes the reported line and the order, but never the byte offset.
				first := slices.MinFunc(list, func(a, b *scanner.Error) int { return a.Pos.Offset - b.Pos.Offset })
				// Count in the text: at the end of a file, the parser's own position can lie past the last line.
				before := approved.Files[name][:first.Pos.Offset]
				line, column = 1+strings.Count(before, "\n"), len(before)-strings.LastIndex(before, "\n")
				for _, entry := range list {
					broken = append(broken, entry.Pos.Offset)
				}
			}
			facts.Diagnostics = append(facts.Diagnostics, []any{"syntax_error", line, column})
		}
		if syntax.Name.Name == "" {
			// The parser returns an empty file when the package clause is missing or unfinished.
			continue
		}
		// Cgo is off, so the Go tool would leave out a file that imports "C" as well.
		included, err := platform.MatchFile(folder, base)
		if err != nil || !included || slices.ContainsFunc(syntax.Imports,
			func(entry *ast.ImportSpec) bool { return entry.Path.Value == `"C"` }) {
			facts.Diagnostics = append(facts.Diagnostics, []any{"excluded_by_build_constraint", 1, 1})
			continue
		}

		owner := modules[folder]
		for parent := folder; owner == nil && parent != ""; owner = modules[parent] {
			parent = strings.TrimSuffix(strings.TrimSuffix(parent, path.Base(parent)), "/")
		}
		importPath := syntax.Name.Name
		if owner != nil {
			importPath = path.Join(owner.path, strings.TrimPrefix(folder, owner.root))
			if strings.HasSuffix(syntax.Name.Name, "_test") {
				importPath += "_test"
			}
		} else {
			facts.Diagnostics = append(facts.Diagnostics, []any{"module_context_missing", 1, 1})
			// Without a module path, nothing can import this folder.
			owner = newModule(folder, "")
		}
		home := slices.IndexFunc(units[folder], func(u *unit) bool { return u.name == syntax.Name.Name })
		if home < 0 {
			home = len(units[folder])
			units[folder] = append(units[folder], &unit{module: owner, importPath: importPath, name: syntax.Name.Name})
		}
		u := units[folder][home]
		if strings.HasSuffix(base, "_test.go") {
			u.tests = append(u.tests, &source{syntax, facts})
		} else {
			u.files = append(u.files, &source{syntax, facts})
		}

		packages := map[string]*types.Package{}
		for _, entry := range syntax.Imports {
			imported, err := strconv.Unquote(entry.Path.Value)
			if err != nil || !usable(imported) {
				continue
			}
			if standIn := u.module.missing(imported); entry.Name != nil {
				packages[entry.Name.Name] = standIn
			} else {
				packages[standIn.Name()] = standIn
			}
			if _, inside := owner.local(imported); inside {
				imported += owner.label
			}
			line, _ := position(entry.Pos())
			facts.Imports = append(facts.Imports, []any{imported, line})
		}

		qualifier := importPath + owner.label
		add := func(kind string, ident *ast.Ident, parent string) int {
			qualified := qualifier + "." + ident.Name
			if parent != "" {
				qualified = qualifier + "." + parent + "." + ident.Name
			}
			line, _ := position(ident.Pos())
			index := len(facts.Declarations)
			facts.Declarations = append(facts.Declarations, []any{kind, ident.Name, qualified, line})
			declarations[ident.Pos()] = declaration{name, index}
			return index
		}
		// Keep the names of types that signatures, structs and interfaces take from other packages. All unknown types
		// compare as equal, so without a name two unrelated signatures would match. An empty interface claims the
		// least about the real type, so the checker still reads every call inside a value of it.
		keepNames := func(node ast.Node) bool {
			if selector, ok := node.(*ast.SelectorExpr); ok {
				left, _ := selector.X.(*ast.Ident)
				if left != nil && packages[left.Name] != nil && packages[left.Name].Scope().Lookup(selector.Sel.Name) == nil {
					name := types.NewTypeName(token.NoPos, packages[left.Name], selector.Sel.Name, nil)
					types.NewNamed(name, types.NewInterfaceType(nil, nil), nil)
					packages[left.Name].Scope().Insert(name)
				}
			}
			return true
		}
		ast.Inspect(syntax, func(node ast.Node) bool {
			if signature, ok := node.(*ast.FuncType); ok {
				ast.Inspect(signature, keepNames)
			}
			return true
		})
		// The parser leaves out what it cannot read, so a declaration around an error can look complete when it is not.
		// It ends an unfinished list at the error itself, so the end position counts as inside.
		hasError := func(from, to token.Pos) bool {
			text := fset.File(from)
			first, last := text.Offset(from), text.Offset(to)
			return slices.ContainsFunc(broken, func(at int) bool { return first <= at && at <= last })
		}
		top := []int{}
		owners := map[string]int{}
		methods := [][2]any{}
		for _, item := range syntax.Decls {
			switch item := item.(type) {
			case *ast.FuncDecl:
				if item.Body != nil && !strings.HasSuffix(base, "_test.go") {
					functions[item.Name.Pos()] = function{u, item, hasError(item.Pos(), item.End())}
				}
				if item.Recv == nil || len(item.Recv.List) == 0 {
					if item.Name.Name != "_" {
						top = append(top, add("function", item.Name, ""))
					}
					continue
				}
				damaged[item.Name.Pos()] = hasError(item.Pos(), item.Type.End()) // An error in the body does not change the signature.
				// Reduce *Box[T] to Box, the name of the declared type.
				receiver := ast.Unparen(item.Recv.List[0].Type)
				if star, ok := receiver.(*ast.StarExpr); ok {
					receiver = ast.Unparen(star.X)
				}
				switch generic := receiver.(type) {
				case *ast.IndexExpr:
					receiver = generic.X
				case *ast.IndexListExpr:
					receiver = generic.X
				}
				if ident, ok := receiver.(*ast.Ident); ok && item.Name.Name != "_" {
					methods = append(methods, [2]any{ident.Name, add("method", item.Name, ident.Name)})
				}
			case *ast.GenDecl:
				for _, spec := range item.Specs {
					switch spec := spec.(type) {
					case *ast.ValueSpec:
						kind := "variable"
						if item.Tok == token.CONST {
							kind = "constant"
						}
						for _, ident := range spec.Names {
							if ident.Name != "_" {
								top = append(top, add(kind, ident, ""))
							}
						}
					case *ast.TypeSpec:
						if spec.Name.Name == "_" {
							continue
						}
						ast.Inspect(spec.Type, keepNames)
						damaged[spec.Name.Pos()] = hasError(spec.Pos(), spec.End())
						kind, relation := "type", ""
						var members *ast.FieldList
						switch body := spec.Type.(type) {
						case *ast.StructType:
							kind, relation, members = "struct", "field", body.Fields
						case *ast.InterfaceType:
							kind, relation, members = "interface", "method", body.Methods
						}
						if spec.Assign.IsValid() {
							kind = "type_alias"
						}
						parent := add(kind, spec.Name, "")
						owners[spec.Name.Name] = parent
						top = append(top, parent)
						if members == nil {
							continue
						}
						for _, member := range members.List {
							// An embedded type is a use of that type, not a new named member.
							for _, ident := range member.Names {
								if ident.Name != "_" {
									facts.Members = append(facts.Members,
										[]any{parent, add(relation, ident, spec.Name.Name), relation})
								}
							}
						}
					}
				}
			}
		}
		// A method can precede its type, so link owners after reading the whole file.
		for _, entry := range methods {
			if parent, ok := owners[entry[0].(string)]; ok {
				facts.Members = append(facts.Members, []any{parent, entry[1], "method"})
			}
		}
		line, _ := position(syntax.Name.Pos())
		facts.Packages = append(facts.Packages, []any{qualifier, line, top})
	}

	// Find the approved declaration of a function. Without one, say why.
	locate := func(object types.Object) (target, reason any) {
		if found, ok := declarations[object.(*types.Func).Origin().Pos()]; ok {
			return []any{found.file, found.index}, nil
		}
		if at := fset.File(object.Pos()); at != nil && result[at.Name()] != nil {
			// The method belongs to an unnamed interface, which has no declaration to point to.
			return nil, "dynamic_call"
		}
		// Packages that were not loaded are empty, so a known function outside the approved files is a standard one.
		return nil, "standard_library_target"
	}
	// Find what the name of a called or passed function refers to.
	resolve := func(u *unit, info *types.Info, name ast.Expr) (ident *ast.Ident, receiver, target, reason any) {
		reason = "missing_type_information"
		switch name := name.(type) {
		case *ast.Ident:
			ident = name
		case *ast.SelectorExpr:
			ident, receiver = name.Sel, types.ExprString(name.X)
			if left, ok := name.X.(*ast.Ident); ok {
				if imported, ok := info.Uses[left].(*types.PkgName); ok {
					if found, inside := u.module.local(imported.Imported().Path()); !inside {
						reason = "external_target"
					} else if found == nil {
						reason = "outside_scope"
					}
				}
			}
		}
		switch object := info.Uses[ident].(type) {
		case *types.Func:
			target, reason = locate(object)
		case *types.Var:
			reason = "dynamic_call"
		}
		return ident, receiver, target, reason
	}

	// Record every call. A target is set only when the type checker names an approved declaration.
	record := func(u *unit, file *source, info *types.Info, root ast.Node, caller token.Pos) {
		var owner any // Null attributes the call to the file.
		if found, ok := declarations[caller]; ok {
			owner = found.index
		}
		ast.Inspect(root, func(node ast.Node) bool {
			call, ok := node.(*ast.CallExpr)
			if !ok {
				return true
			}
			callee := ast.Unparen(call.Fun)
			switch generic := callee.(type) {
			case *ast.IndexExpr:
				callee = ast.Unparen(generic.X)
			case *ast.IndexListExpr:
				callee = ast.Unparen(generic.X)
			}
			// A conversion or a built-in function is not a call to source code.
			if kind, ok := info.Types[callee]; ok && (kind.IsType() || kind.IsBuiltin()) {
				return true
			}
			ident := &ast.Ident{NamePos: call.Pos(), Name: "<expression>"}
			var receiver, target, reason any = nil, nil, "dynamic_call"
			switch callee.(type) {
			case *ast.Ident, *ast.SelectorExpr:
				ident, receiver, target, reason = resolve(u, info, callee)
			}
			line, column := position(ident.Pos())
			file.facts.Sites = append(file.facts.Sites,
				[]any{owner, receiver, ident.Name, line, column, len(call.Args), target, reason})
			return true
		})
	}

	// Record a relation once, in the file whose line shows it. A declaration outside the approved files,
	// such as a standard library method, cannot take part.
	related := map[[2]token.Pos]bool{}
	relate := func(relation string, source, target, shown token.Pos) {
		from, hasSource := declarations[source]
		to, hasTarget := declarations[target]
		if !hasSource || !hasTarget || source == target || related[[2]token.Pos{source, target}] {
			return
		}
		related[[2]token.Pos{source, target}] = true
		facts := result[declarations[shown].file]
		facts.Relations = append(facts.Relations, []any{relation, []any{from.file, from.index}, []any{to.file, to.index},
			facts.Declarations[declarations[shown].index][3]})
	}
	// group holds the comparable types of one checked package. Interfaces declared in tests stay in their group,
	// because production code never points to a test declaration.
	type group struct {
		module               *module
		test                 bool
		concrete, interfaces []*types.Named
	}
	groups := []group{}
	interfaces := map[*module][]*types.Named{}
	folders := make([]string, 0, len(units))
	for folder := range units {
		folders = append(folders, folder)
	}
	sort.Strings(folders)
	for _, folder := range folders {
		for _, u := range units[folder] {
			u.load()
			type pass struct {
				files   []*source
				info    *types.Info
				checked *types.Package
			}
			passes := []pass{{u.files, u.info, u.checked}}
			if len(u.tests) > 0 {
				// Tests see the production files, but only their own calls and types belong to this pass.
				checked, info := u.module.check(u.importPath, slices.Concat(u.files, u.tests))
				passes = append(passes, pass{u.tests, info, checked})
			}
			for index, pass := range passes {
				for _, file := range pass.files {
					for _, item := range file.syntax.Decls {
						switch item := item.(type) {
						case *ast.FuncDecl:
							if item.Body != nil {
								record(u, file, pass.info, item.Body, item.Name.Pos())
							}
						case *ast.GenDecl:
							for _, spec := range item.Specs {
								values, ok := spec.(*ast.ValueSpec)
								if !ok {
									continue
								}
								for i, value := range values.Values {
									// One call can initialize several names; attribute it to the first.
									ident := values.Names[0]
									if len(values.Names) == len(values.Values) {
										ident = values.Names[i]
									}
									record(u, file, pass.info, value, ident.Pos())
								}
							}
						}
					}
				}

				found := group{module: u.module, test: index > 0}
				for _, name := range pass.checked.Scope().Names() {
					object, ok := pass.checked.Scope().Lookup(name).(*types.TypeName)
					if !ok || object.IsAlias() {
						continue
					}
					named, ok := object.Type().(*types.Named)
					at, declared := declarations[object.Pos()]
					if !ok || !declared {
						continue
					}
					body, isInterface := named.Underlying().(*types.Interface)
					// The test pass checks production types again. Only its interfaces matter, as targets for test types.
					repeated := found.test && !strings.HasSuffix(at.file, "_test.go")
					if repeated && !isInterface {
						continue
					}
					// Members already link a method to a type in the same file.
					for method := range named.Methods() {
						if declarations[method.Pos()].file != at.file {
							relate("method", object.Pos(), method.Pos(), method.Pos())
						}
					}

					// Follow embedded types to the end: one that is missing or damaged could add or hide any method.
					type embedded struct {
						part  types.Type
						above []*types.Named // The types that lead to this one.
					}
					unloaded := false
					seen := map[types.Type]bool{}
					for pending := []embedded{{part: named}}; len(pending) > 0; {
						for alias, ok := pending[0].part.(*types.Alias); ok; alias, ok = alias.Rhs().(*types.Alias) {
							unloaded = unloaded || damaged[alias.Obj().Pos()]
						}
						part, above := types.Unalias(pending[0].part), pending[0].above
						pending = pending[1:]
						if pointer, ok := part.(*types.Pointer); ok {
							part = types.Unalias(pointer.Elem())
						}
						if seen[part] {
							continue
						}
						seen[part] = true
						if part, ok := part.(*types.Named); ok {
							unloaded = unloaded || damaged[part.Obj().Pos()]
							if owner := part.Obj().Pkg(); owner != nil && u.module.empty[owner.Path()] == owner {
								unloaded = true
							}
							same := func(other *types.Named) bool { return other.Origin() == part.Origin() }
							if first := slices.IndexFunc(above, same); first >= 0 {
								// A recursive type ends here. Go rejects one that grows at each step, such as
								// Loop[T] around Loop[*T], because its method set never ends.
								unloaded = unloaded || !types.Identical(above[first], part)
								continue
							}
							above = append(slices.Clone(above), part)
						}
						switch body := part.Underlying().(type) {
						case *types.Basic:
							unloaded = unloaded || body.Kind() == types.Invalid
						case *types.Struct:
							for field := range body.Fields() {
								if field.Embedded() {
									pending = append(pending, embedded{field.Type(), above})
								}
							}
						case *types.Interface:
							for part := range body.EmbeddedTypes() {
								pending = append(pending, embedded{part, above})
							}
						}
					}

					// A pointer has every method of its type, so it covers both kinds of receiver.
					var receiver types.Type = types.NewPointer(named)
					if isInterface {
						receiver = named
					}
					methods := &types.MethodSet{}
					if !unloaded {
						methods = types.NewMethodSet(receiver)
					}
					// Look for an unknown type anywhere in the signatures. A named type is known by its name.
					unknown := false
					pending := []types.Type{}
					for method := range methods.Methods() {
						pending = append(pending, method.Type())
						// The part that remains of a damaged signature can match by accident.
						unloaded = unloaded || damaged[method.Obj().Pos()]
					}
					for len(pending) > 0 {
						part := types.Unalias(pending[0])
						pending = pending[1:]
						switch part := part.(type) {
						case *types.Basic:
							unknown = unknown || part.Kind() == types.Invalid
						case *types.Named:
							pending = slices.AppendSeq(pending, part.TypeArgs().Types())
						case *types.Map:
							pending = append(pending, part.Key(), part.Elem())
						case interface{ Elem() types.Type }: // Pointer, slice, array or channel.
							pending = append(pending, part.Elem())
						case *types.Signature:
							pending = append(pending, part.Params(), part.Results())
						case *types.Tuple:
							for variable := range part.Variables() {
								pending = append(pending, variable.Type())
							}
						case *types.Struct:
							for field := range part.Fields() {
								pending = append(pending, field.Type())
							}
						case *types.Interface:
							// An unnamed interface compares by its methods, so an embedded type could hide some.
							unknown = unknown || part.NumEmbeddeds() > 0
							for method := range part.Methods() {
								pending = append(pending, method.Type())
							}
						}
					}

					usable, reason := true, ""
					switch {
					case unloaded:
						usable, reason = false, "implementation_context_missing"
					case methods.Len() == 0 || isInterface && !body.IsMethodSet():
						usable = false // Nothing to compare, or an interface that is only valid as a type constraint.
					case named.TypeParams().Len() > 0:
						usable, reason = false, "generic_implementation_unsupported"
					case unknown:
						// A type keeps its other methods, because an unknown one never matches a known signature.
						usable, reason = !isInterface, "implementation_context_missing"
					}
					if reason != "" && !repeated {
						line, column := position(object.Pos())
						result[at.file].Diagnostics = append(result[at.file].Diagnostics, []any{reason, line, column})
					}
					switch {
					case !usable:
					case !isInterface:
						found.concrete = append(found.concrete, named)
					case found.test:
						found.interfaces = append(found.interfaces, named)
					default:
						interfaces[u.module] = append(interfaces[u.module], named)
					}
				}
				groups = append(groups, found)
			}
		}
	}

	// Compare each type with every interface of its module. A match means that the type can be used there,
	// not that it is the one that runs.
	for _, group := range groups {
		for _, target := range slices.Concat(interfaces[group.module], group.interfaces) {
			body := target.Underlying().(*types.Interface)
			for _, named := range group.concrete {
				if !types.Implements(types.NewPointer(named), body) {
					continue
				}
				relate("implements", named.Obj().Pos(), target.Obj().Pos(), named.Obj().Pos())
				for wanted := range body.Methods() {
					object, _, _ := types.LookupFieldOrMethod(named, true, wanted.Pkg(), wanted.Name())
					method, ok := object.(*types.Func)
					// A test type can embed a production type, which says nothing about production code.
					if ok && (!group.test || strings.HasSuffix(declarations[method.Origin().Pos()].file, "_test.go")) {
						relate("implements", method.Origin().Pos(), wanted.Origin().Pos(), method.Origin().Pos())
					}
				}
			}
		}
	}

	// Read the routes last, when every package is checked. Tests register routes too, but those are not endpoints.
	reader := routeReader{functions: functions, resolve: resolve, locate: locate,
		followed: map[string]bool{}, unclear: map[token.Pos]bool{}}
	for _, folder := range folders {
		for _, u := range units[folder] {
			for _, file := range u.files {
				for _, item := range file.syntax.Decls {
					start := &place{unit: u, values: map[types.Object]any{}}
					switch item := item.(type) {
					case *ast.FuncDecl:
						if item.Body != nil {
							start.inside, start.damaged = []token.Pos{item.Name.Pos()}, functions[item.Name.Pos()].damaged
							reader.visit(start, item.Body, false)
						}
					case *ast.GenDecl:
						reader.visit(start, &ast.DeclStmt{Decl: item}, false)
					}
				}
			}
		}
	}
	sort.SliceStable(reader.routes, func(i, j int) bool { return reader.routes[i].at < reader.routes[j].at })
	for _, entry := range reader.routes {
		if !reader.unclear[entry.at] {
			delete(reader.unclear, entry.at)
		}
		line, _ := position(entry.at)
		handlerLine, column := position(entry.handler.Pos())
		facts := result[fset.File(entry.at).Name()]
		facts.Routes = append(facts.Routes, []any{entry.name, line, entry.receiver, entry.handler.Name, handlerLine, column,
			entry.target, entry.reason, entry.conditional})
	}
	for _, at := range slices.Sorted(maps.Keys(reader.unclear)) {
		line, column := position(at)
		facts := result[fset.File(at).Name()]
		facts.Diagnostics = append(facts.Diagnostics, []any{"dynamic_route", line, column})
	}

	// Read the HTTP requests that the code sends. First learn who calls each function and where each variable and
	// field gets its value. A test is not a place where the product sends a request.
	requests := requestReader{functions: functions, parameters: map[*types.Var]parameter{}, assigned: map[*types.Var][]assignment{},
		names: map[*types.Var]string{}, callers: map[*types.Func][]use{}, callersLeft: 200_000}
	sent := []use{}
	for _, folder := range folders {
		for _, u := range units[folder] {
			for _, file := range u.files {
				var inside string // The function that contains the visited code, for the full name of its variables.
				var owner token.Pos
				damagedBody := false
				assign := func(target ast.Expr, value ast.Expr, adds bool) {
					name, _ := ast.Unparen(target).(*ast.Ident)
					if selector, ok := ast.Unparen(target).(*ast.SelectorExpr); ok {
						name = selector.Sel
					}
					if name == nil {
						return
					}
					if variable, ok := u.info.ObjectOf(name).(*types.Var); ok {
						variable = variable.Origin()
						requests.assigned[variable] = append(requests.assigned[variable], assignment{u, value, adds})
						if requests.names[variable] == "" && !variable.IsField() {
							requests.names[variable] = inside + name.Name
						}
					}
				}
				visit := func(node ast.Node) bool {
					switch node := node.(type) {
					case *ast.AssignStmt:
						for i, target := range node.Lhs {
							var value ast.Expr
							if len(node.Lhs) == len(node.Rhs) && slices.Contains([]token.Token{token.ASSIGN, token.DEFINE, token.ADD_ASSIGN}, node.Tok) {
								value = node.Rhs[i]
							}
							assign(target, value, value != nil && node.Tok == token.ADD_ASSIGN)
						}
					case *ast.ValueSpec:
						for i, name := range node.Names {
							if len(node.Names) == len(node.Values) {
								assign(name, node.Values[i], false)
							} else if len(node.Values) > 0 {
								assign(name, nil, false)
							}
						}
					case *ast.RangeStmt:
						assign(node.Key, nil, false)
						assign(node.Value, nil, false)
					case *ast.UnaryExpr:
						// Code that holds the address can change the value.
						if node.Op == token.AND {
							assign(node.X, nil, false)
						}
					case *ast.CompositeLit:
						kind := u.info.TypeOf(node)
						if kind == nil {
							break
						}
						if pointer, ok := kind.Underlying().(*types.Pointer); ok {
							kind = pointer.Elem()
						}
						body, ok := kind.Underlying().(*types.Struct)
						for i, element := range node.Elts {
							if pair, named := element.(*ast.KeyValueExpr); named && ok {
								assign(pair.Key, pair.Value, false)
							} else if ok && i < body.NumFields() {
								field := body.Field(i).Origin()
								requests.assigned[field] = append(requests.assigned[field], assignment{u, element, false})
							}
						}
					case *ast.CallExpr:
						name, _ := ast.Unparen(node.Fun).(*ast.Ident)
						if selector, ok := ast.Unparen(node.Fun).(*ast.SelectorExpr); ok && !u.info.Types[selector.X].IsType() {
							name = selector.Sel
						}
						if name == nil || damagedBody {
							break
						}
						if called, ok := u.info.Uses[name].(*types.Func); ok {
							entry := use{node, name, u, owner, called.Origin()}
							if sends, ok := senders[called.FullName()]; ok && max(sends.methodAt, sends.urlAt) < len(node.Args) {
								sent = append(sent, entry)
							} else if _, declared := functions[called.Origin().Pos()]; declared {
								requests.callers[called.Origin()] = append(requests.callers[called.Origin()], entry)
							}
						}
					}
					return true
				}
				for _, item := range file.syntax.Decls {
					switch item := item.(type) {
					case *ast.FuncDecl:
						object, ok := u.info.Defs[item.Name].(*types.Func)
						if !ok || item.Body == nil {
							continue
						}
						inside, owner, damagedBody = u.name+"."+item.Name.Name+".", item.Name.Pos(), functions[item.Name.Pos()].damaged
						signature := object.Signature()
						if receiver := signature.Recv(); receiver != nil {
							kind := receiver.Type()
							if pointer, ok := kind.(*types.Pointer); ok {
								kind = pointer.Elem()
							}
							if named, ok := kind.(*types.Named); ok {
								inside = u.name + "." + named.Obj().Name() + "." + item.Name.Name + "."
							}
						}
						for i := range signature.Params().Len() {
							variable := signature.Params().At(i)
							requests.names[variable] = inside + variable.Name()
							if !signature.Variadic() || i < signature.Params().Len()-1 {
								requests.parameters[variable] = parameter{object, i}
							}
						}
						ast.Inspect(item.Body, visit)
					case *ast.GenDecl:
						inside, damagedBody = u.name+".", false
						for _, spec := range item.Specs {
							switch spec := spec.(type) {
							case *ast.ValueSpec:
								owner = spec.Names[0].Pos()
								ast.Inspect(spec, visit)
							case *ast.TypeSpec:
								body, ok := spec.Type.(*ast.StructType)
								if !ok {
									continue
								}
								for _, field := range body.Fields.List {
									for _, name := range field.Names {
										if variable, ok := u.info.Defs[name].(*types.Var); ok {
											requests.names[variable] = inside + spec.Name.Name + "." + name.Name
										}
									}
								}
							}
						}
					}
				}
			}
		}
	}
	places, found := []use{}, map[*ast.CallExpr][]request{}
	for _, entry := range sent {
		for _, settled := range requests.settle(senders[entry.callee.FullName()], []use{entry}) {
			if found[settled.at.call] == nil {
				places = append(places, settled.at)
			}
			for _, request := range settled.requests {
				if !slices.Contains(found[settled.at.call], request) {
					found[settled.at.call] = append(found[settled.at.call], request)
				}
			}
		}
	}
	sort.SliceStable(places, func(i, j int) bool { return places[i].name.Pos() < places[j].name.Pos() })
	for _, at := range places {
		line, column := position(at.name.Pos())
		facts := result[fset.File(at.name.Pos()).Name()]
		var caller any // Null attributes the request to the file.
		if declared, ok := declarations[at.owner]; ok {
			caller = declared.index
		}
		slices.SortFunc(found[at.call], func(a, b request) int {
			return strings.Compare(a.base+" "+a.address+" "+a.method, b.base+" "+b.address+" "+b.method)
		})
		for _, entry := range found[at.call] {
			row := []any{caller, line, column, nil, nil, nil, len(found[at.call]) > 1}
			if entry.method != "" {
				row[3] = entry.method
			}
			if entry.address != "" {
				row[4], row[5] = entry.base, entry.address
			}
			facts.Requests = append(facts.Requests, row)
		}
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		os.Exit(1)
	}
}
