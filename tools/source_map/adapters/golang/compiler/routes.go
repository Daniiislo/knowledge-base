package main

import (
	"fmt"
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
	"maps"
	"path"
	"slices"
	"strings"
)

// These packages identify the Goravel router. A method name such as Get never makes a route by itself.
const (
	routePackage  = "github.com/goravel/framework/contracts/route"
	facadePackage = "github.com/goravel/framework/facades"
)

// router is a Goravel router value. Its prefix is not known when the code computes it or no caller is known.
type router struct {
	prefix string
	known  bool
}

// join adds a path like the framework does: one slash between the parts, and nothing for an empty part.
func (r router) join(part string) router {
	if part != "" {
		r.prefix += "/" + strings.TrimLeft(part, "/")
	}
	return r
}

// flow says whether the statements after a statement still run.
type flow int

const (
	goesOn flow = iota
	mayLeave
	leaves
)

// function is a declared function with a body that the reader can follow.
type function struct {
	unit    *unit
	decl    *ast.FuncDecl
	damaged bool // The parser can move statements to another block when one contains a syntax error.
}

// place is what the reader knows where it stands: the package, the variables and the functions that it is inside.
type place struct {
	unit   *unit
	values map[types.Object]any // Each entry is a router or a constant.Value.
	inside []token.Pos
	// damaged is set inside a function with a syntax error and in every function that it calls with a router.
	damaged bool
}

// route is one registered endpoint. A registration in a shared function can produce several.
type route struct {
	at                       token.Pos
	name                     string
	handler                  *ast.Ident
	receiver, target, reason any
	conditional              bool
}

// routeReader follows the statements that register routes. It never runs them.
type routeReader struct {
	functions map[token.Pos]function
	// resolve finds the declaration that a name refers to, and locate does so for a known object.
	resolve  func(u *unit, info *types.Info, name ast.Expr) (ident *ast.Ident, receiver, target, reason any)
	locate   func(object types.Object) (target, reason any)
	routes   []*route
	followed map[string]bool
	// unclear holds registrations without a full path or handler. The value is false when only the router was
	// unknown, because another caller can still supply it.
	unclear map[token.Pos]bool
}

// router reads an expression as a Goravel router. ok is false for every other value.
func (r *routeReader) router(at *place, expr ast.Expr) (found router, ok bool) {
	expr = ast.Unparen(expr)
	info := at.unit.info
	if call, isCall := expr.(*ast.CallExpr); isCall {
		if method, isMethod := ast.Unparen(call.Fun).(*ast.SelectorExpr); isMethod {
			switch method.Sel.Name {
			case "Route":
				if left, isName := method.X.(*ast.Ident); isName {
					if imported, isPackage := info.Uses[left].(*types.PkgName); isPackage && imported.Imported().Path() == facadePackage {
						return router{known: true}, true
					}
				}
			case "Prefix", "Middleware", "WithoutMiddleware":
				if found, ok = r.router(at, method.X); !ok {
					break
				}
				if method.Sel.Name == "Prefix" && len(call.Args) == 1 {
					part := r.value(at, call.Args[0])
					if part == nil || part.Kind() != constant.String {
						return router{}, true
					}
					found = found.join(constant.StringVal(part))
				}
				return found, true
			}
		}
	}
	if name, isName := expr.(*ast.Ident); isName {
		if held, isRouter := at.values[info.ObjectOf(name)].(router); isRouter {
			return held, true
		}
	}
	// Only the root of all routes has the type Route. A value of the type Router can already carry a prefix.
	if named, isNamed := types.Unalias(info.TypeOf(expr)).(*types.Named); isNamed && named.Obj().Pkg() != nil &&
		named.Obj().Pkg().Path() == routePackage {
		return router{known: named.Obj().Name() == "Route"}, named.Obj().Name() == "Route" || named.Obj().Name() == "Router"
	}
	return router{}, false
}

// value returns what an expression always evaluates to here, or nil. A variable counts while its value is certain.
func (r *routeReader) value(at *place, expr ast.Expr) constant.Value {
	expr = ast.Unparen(expr)
	if known := at.unit.info.Types[expr].Value; known != nil {
		return known
	}
	switch expr := expr.(type) {
	case *ast.Ident:
		held, _ := at.values[at.unit.info.ObjectOf(expr)].(constant.Value)
		return held
	case *ast.UnaryExpr:
		if x := r.value(at, expr.X); x != nil && x.Kind() == constant.Bool && expr.Op == token.NOT {
			return constant.UnaryOp(token.NOT, x, 0)
		}
	case *ast.BinaryExpr:
		x, y := r.value(at, expr.X), r.value(at, expr.Y)
		if x == nil || y == nil || x.Kind() != y.Kind() {
			return nil
		}
		switch {
		case expr.Op == token.EQL || expr.Op == token.NEQ:
			return constant.MakeBool(constant.Compare(x, expr.Op, y))
		case x.Kind() == constant.String && expr.Op == token.ADD,
			x.Kind() == constant.Bool && (expr.Op == token.LAND || expr.Op == token.LOR):
			return constant.BinaryOp(x, expr.Op, y)
		}
	}
	return nil
}

// visit follows a statement or an expression. maybe says that the program may skip it.
func (r *routeReader) visit(at *place, node ast.Node, maybe bool) flow {
	switch node := node.(type) {
	case *ast.BlockStmt:
		end := goesOn
		for _, statement := range node.List {
			switch r.visit(at, statement, maybe) {
			case leaves:
				return leaves
			case mayLeave:
				maybe, end = true, mayLeave
			}
		}
		return end
	case *ast.IfStmt:
		if node.Init != nil {
			r.visit(at, node.Init, maybe)
		}
		r.visit(at, node.Cond, maybe)
		if known := r.value(at, node.Cond); known != nil && known.Kind() == constant.Bool {
			// A caller can pass a constant that selects one side.
			if constant.BoolVal(known) {
				return r.visit(at, node.Body, maybe)
			} else if node.Else != nil {
				return r.visit(at, node.Else, maybe)
			}
			return goesOn
		}
		first, second := r.branch(at, node.Body), goesOn
		if node.Else != nil {
			second = r.branch(at, node.Else)
		}
		if first == second {
			return first
		}
		return mayLeave
	case *ast.ForStmt, *ast.RangeStmt, *ast.SwitchStmt, *ast.TypeSwitchStmt, *ast.SelectStmt:
		bodies, times := []ast.Stmt{}, 1
		switch node := node.(type) {
		case *ast.ForStmt:
			// The second round sees a variable that the first one changed, and then no longer trusts it.
			bodies, times = append(bodies, node.Body), 2
			if node.Init != nil {
				r.visit(at, node.Init, maybe)
			}
		case *ast.RangeStmt:
			bodies, times = append(bodies, node.Body), 2
			r.visit(at, node.X, maybe)
		case *ast.SwitchStmt:
			bodies = node.Body.List
			if node.Init != nil {
				r.visit(at, node.Init, maybe)
			}
		case *ast.TypeSwitchStmt:
			bodies = node.Body.List
		case *ast.SelectStmt:
			bodies = node.Body.List
		}
		end := goesOn
		for range times {
			for _, body := range bodies {
				switch clause := body.(type) {
				case *ast.CaseClause:
					body = &ast.BlockStmt{List: clause.Body}
				case *ast.CommClause:
					body = &ast.BlockStmt{List: clause.Body}
				}
				if r.branch(at, body) != goesOn {
					end = mayLeave
				}
			}
		}
		return end
	case *ast.LabeledStmt:
		return r.visit(at, node.Stmt, maybe)
	case *ast.DeclStmt:
		for _, spec := range node.Decl.(*ast.GenDecl).Specs {
			if values, ok := spec.(*ast.ValueSpec); ok {
				names := make([]ast.Expr, len(values.Names))
				for i, name := range values.Names {
					names[i] = name
				}
				r.visit(at, &ast.AssignStmt{Lhs: names, Tok: token.DEFINE, Rhs: values.Values}, maybe)
			}
		}
		return goesOn
	case *ast.AssignStmt:
		held := make([]any, len(node.Lhs))
		for i, value := range node.Rhs {
			r.visit(at, value, maybe)
			if len(node.Lhs) != len(node.Rhs) || node.Tok != token.ASSIGN && node.Tok != token.DEFINE {
				continue
			}
			if found, ok := r.router(at, value); ok {
				held[i] = found
			} else if known := r.value(at, value); known != nil {
				held[i] = known
			}
		}
		for i, target := range node.Lhs {
			if name, ok := target.(*ast.Ident); ok && at.unit.info.ObjectOf(name) != nil {
				if delete(at.values, at.unit.info.ObjectOf(name)); held[i] != nil {
					at.values[at.unit.info.ObjectOf(name)] = held[i]
				}
			}
		}
		return goesOn
	}

	// Look for calls inside any other statement or expression.
	ast.Inspect(node, func(child ast.Node) bool {
		switch child := child.(type) {
		case *ast.FuncLit:
			// Nothing shows here when the function runs, or whether it does.
			r.branch(at, child.Body)
			return false
		case *ast.CallExpr:
			on, isRouter := router{}, false
			method, _ := ast.Unparen(child.Fun).(*ast.SelectorExpr)
			if method != nil {
				on, isRouter = r.router(at, method.X)
			}
			if !isRouter {
				// A project splits its routes over functions that receive the router.
				args, passes := make([]any, len(child.Args)), false
				for i, arg := range child.Args {
					if found, ok := r.router(at, arg); ok {
						args[i], passes = found, true
					} else if known := r.value(at, arg); known != nil {
						args[i] = known
					}
				}
				if passes {
					r.enter(at, child.Fun, args, maybe)
				}
				return true
			}
			switch name := method.Sel.Name; name {
			case "Group":
				if len(child.Args) == 1 && r.enter(at, child.Args[0], []any{on}, maybe) {
					// The argument is done. Only the chain before the call can hold more.
					r.visit(at, child.Fun, maybe)
					return false
				}
				r.unclear[method.Sel.Pos()] = true
			case "Any", "Delete", "Get", "Options", "Patch", "Post", "Put":
				if len(child.Args) != 2 {
					break
				}
				entry := &route{at: method.Sel.Pos(), name: strings.ToUpper(name), conditional: maybe}
				computed := false
				switch handler := ast.Unparen(child.Args[1]).(type) {
				case *ast.FuncLit:
					// The code of this handler stands at the route itself.
					entry.handler, entry.reason = &ast.Ident{NamePos: handler.Pos(), Name: "<function>"}, "inline_handler"
				case *ast.Ident, *ast.SelectorExpr:
					entry.handler, entry.receiver, entry.target, entry.reason = r.resolve(at.unit, at.unit.info, handler)
					computed = entry.reason == "dynamic_call"
				default:
					computed = true
				}
				r.register(at, entry, on, child.Args[0], "", computed)
			case "Resource":
				if len(child.Args) != 2 {
					break
				}
				controller := ast.Unparen(child.Args[1])
				for _, action := range [][3]string{{"GET", "", "Index"}, {"POST", "", "Store"}, {"GET", "/{id}", "Show"},
					{"PUT", "/{id}", "Update"}, {"PATCH", "/{id}", "Update"}, {"DELETE", "/{id}", "Destroy"}} {
					entry := &route{at: method.Sel.Pos(), name: action[0], conditional: maybe,
						handler: &ast.Ident{NamePos: controller.Pos(), Name: action[2]}, reason: "missing_type_information"}
					if kind := at.unit.info.TypeOf(controller); kind != nil {
						object, _, _ := types.LookupFieldOrMethod(kind, true, nil, action[2])
						if _, ok := object.(*types.Func); ok {
							entry.target, entry.reason = r.locate(object)
						}
					}
					r.register(at, entry, on, child.Args[0], action[1], false)
				}
			}
		}
		return true
	})
	if _, ok := node.(*ast.ReturnStmt); ok {
		return leaves
	}
	return goesOn
}

// branch follows code that may not run. Afterwards, a variable that it changed has no certain value.
func (r *routeReader) branch(at *place, body ast.Node) flow {
	inner := *at
	inner.values = maps.Clone(at.values)
	end := r.visit(&inner, body, true)
	for object, held := range at.values {
		if inner.values[object] == held {
			continue
		}
		if delete(at.values, object); held != nil {
			if _, ok := held.(router); ok {
				at.values[object] = router{}
			}
		}
	}
	return end
}

// register keeps a route when its path and handler are certain, and otherwise remembers where the code computes them.
func (r *routeReader) register(at *place, entry *route, on router, pattern ast.Expr, suffix string, computed bool) {
	part := r.value(at, pattern)
	if !on.known || computed || at.damaged || part == nil || part.Kind() != constant.String {
		r.unclear[entry.at] = r.unclear[entry.at] || on.known
		return
	}
	// The server cleans repeated slashes and keeps a slash at the end.
	full := on.join(constant.StringVal(part) + suffix).prefix
	entry.name += " " + path.Join("/", full)
	if strings.HasSuffix(full, "/") && !strings.HasSuffix(entry.name, "/") {
		entry.name += "/"
	}
	same := slices.IndexFunc(r.routes, func(other *route) bool { return other.at == entry.at && other.name == entry.name })
	if same < 0 {
		r.routes = append(r.routes, entry)
	} else {
		r.routes[same].conditional = r.routes[same].conditional && entry.conditional
	}
}

// enter follows a function with the routers and constants that the caller passes. It returns false without a body.
func (r *routeReader) enter(at *place, callee ast.Expr, args []any, maybe bool) bool {
	next, params, body := *at, (*ast.FieldList)(nil), (*ast.BlockStmt)(nil)
	switch callee := ast.Unparen(callee).(type) {
	case *ast.FuncLit:
		// A closure still sees the variables around it.
		next.values, params, body = maps.Clone(at.values), callee.Type.Params, callee.Body
	case *ast.Ident, *ast.SelectorExpr:
		name, _ := callee.(*ast.Ident)
		if selector, ok := callee.(*ast.SelectorExpr); ok {
			name = selector.Sel
		}
		object, ok := at.unit.info.Uses[name].(*types.Func)
		if !ok {
			return false
		}
		declared, ok := r.functions[object.Origin().Pos()]
		if !ok {
			return false
		}
		key := fmt.Sprint(object.Origin().Pos(), maybe, at.damaged)
		for _, arg := range args {
			if known, ok := arg.(constant.Value); ok {
				key += " " + known.ExactString()
			} else {
				key += fmt.Sprintf(" %+v", arg)
			}
		}
		if r.followed[key] || slices.Contains(at.inside, object.Origin().Pos()) {
			return true
		}
		r.followed[key] = true
		next = place{declared.unit, map[types.Object]any{}, append(slices.Clone(at.inside), object.Origin().Pos()),
			at.damaged || declared.damaged}
		params, body = declared.decl.Type.Params, declared.decl.Body
	default:
		return false
	}
	index := 0
	for _, field := range params.List {
		if _, variadic := field.Type.(*ast.Ellipsis); variadic {
			break
		}
		for _, name := range field.Names {
			if object := next.unit.info.Defs[name]; object != nil && index < len(args) && args[index] != nil {
				next.values[object] = args[index]
			}
			index++
		}
		if len(field.Names) == 0 {
			index++
		}
	}
	r.visit(&next, body, maybe)
	return true
}
