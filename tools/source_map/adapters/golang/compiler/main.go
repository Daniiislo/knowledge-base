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
	info := &types.Info{Types: map[ast.Expr]types.TypeAndValue{}, Uses: map[*ast.Ident]types.Object{}}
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
	return m.empty[importPath], nil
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
		result[name] = &fileFacts{[][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}, [][]any{}}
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
	for _, name := range names {
		if !strings.HasSuffix(strings.ToLower(name), ".go") {
			continue
		}
		facts := result[name]
		folder, base := path.Split(name)
		folder = strings.TrimSuffix(folder, "/")
		// Without AllErrors, the parser drops the whole file after ten errors.
		syntax, err := parser.ParseFile(fset, name, approved.Files[name], parser.SkipObjectResolution|parser.AllErrors)
		if err != nil {
			line, column := 1, 1
			if list, ok := err.(scanner.ErrorList); ok && len(list) > 0 {
				// A //line comment changes the reported line and the order, but never the byte offset.
				first := slices.MinFunc(list, func(a, b *scanner.Error) int { return a.Pos.Offset - b.Pos.Offset })
				// Count in the text: at the end of a file, the parser's own position can lie past the last line.
				before := approved.Files[name][:first.Pos.Offset]
				line, column = 1+strings.Count(before, "\n"), len(before)-strings.LastIndex(before, "\n")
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
		if u := units[folder][home]; strings.HasSuffix(base, "_test.go") {
			u.tests = append(u.tests, &source{syntax, facts})
		} else {
			u.files = append(u.files, &source{syntax, facts})
		}

		for _, entry := range syntax.Imports {
			imported, err := strconv.Unquote(entry.Path.Value)
			if err != nil || !usable(imported) {
				continue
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
		top := []int{}
		owners := map[string]int{}
		methods := [][2]any{}
		for _, item := range syntax.Decls {
			switch item := item.(type) {
			case *ast.FuncDecl:
				if item.Recv == nil || len(item.Recv.List) == 0 {
					if item.Name.Name != "_" {
						top = append(top, add("function", item.Name, ""))
					}
					continue
				}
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
			switch callee := callee.(type) {
			case *ast.Ident:
				ident, reason = callee, "missing_type_information"
			case *ast.SelectorExpr:
				ident, reason, receiver = callee.Sel, "missing_type_information", types.ExprString(callee.X)
				if left, ok := callee.X.(*ast.Ident); ok {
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
				reason = "external_target"
				if found, ok := declarations[object.Origin().Pos()]; ok {
					target, reason = []any{found.file, found.index}, nil
				} else if at := fset.File(object.Pos()); at != nil && result[at.Name()] != nil {
					// The method belongs to an unnamed interface, which has no declaration to point to.
					reason = "dynamic_call"
				}
			case *types.Var:
				reason = "dynamic_call"
			}
			line, column := position(ident.Pos())
			file.facts.Sites = append(file.facts.Sites,
				[]any{owner, receiver, ident.Name, line, column, len(call.Args), target, reason})
			return true
		})
	}
	folders := make([]string, 0, len(units))
	for folder := range units {
		folders = append(folders, folder)
	}
	sort.Strings(folders)
	for _, folder := range folders {
		for _, u := range units[folder] {
			u.load()
			passes := []struct {
				files []*source
				info  *types.Info
			}{{u.files, u.info}}
			if len(u.tests) > 0 {
				// Tests see the production files, but only their own calls belong to this pass.
				_, info := u.module.check(u.importPath, slices.Concat(u.files, u.tests))
				passes = append(passes, struct {
					files []*source
					info  *types.Info
				}{u.tests, info})
			}
			for _, pass := range passes {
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
			}
		}
	}
	if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
		os.Exit(1)
	}
}
