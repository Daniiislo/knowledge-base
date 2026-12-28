package main

import (
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
	"net/url"
	"regexp"
	"slices"
	"strings"
	"unicode"
)

const (
	maxValues = 16
	maxDepth  = 8
)

// sender describes a function of net/http that sends or prepares a request, by the places of its arguments.
type sender struct {
	method   string // Set when the function decides the method itself.
	methodAt int
	urlAt    int
}

var senders = map[string]sender{
	"net/http.NewRequest":            {methodAt: 0, urlAt: 1},
	"net/http.NewRequestWithContext": {methodAt: 1, urlAt: 2},
	"net/http.Get":                   {method: "GET"},
	"net/http.Head":                  {method: "HEAD"},
	"net/http.Post":                  {method: "POST"},
	"net/http.PostForm":              {method: "POST"},
	"(*net/http.Client).Get":         {method: "GET"},
	"(*net/http.Client).Head":        {method: "HEAD"},
	"(*net/http.Client).Post":        {method: "POST"},
	"(*net/http.Client).PostForm":    {method: "POST"},
}

// part is a piece of a text. An open part is known only at run time, and its text is a name for it.
type part struct {
	text  string
	open  bool
	named bool       // The name belongs to a setting or a variable, so it says more than a piece of source text.
	given *types.Var // The parameter behind an open part, which a caller can still supply.
}

// parameter says which argument of a function a variable receives.
type parameter struct {
	function *types.Func
	index    int
}

// assignment is one place that gives a variable or a field a value. The value is nil when it cannot be followed.
type assignment struct {
	unit  *unit
	value ast.Expr
	adds  bool
}

// use is one call of a declared function, or of a function that sends a request.
type use struct {
	call   *ast.CallExpr
	name   *ast.Ident
	unit   *unit
	owner  token.Pos // The declaration that contains the call.
	callee *types.Func
}

// scope holds the call that supplies the parameters of a function, and the scope of that call.
type scope struct {
	use   use
	outer *scope
}

// request is what one call sends. A field is empty when the source does not settle it, except the base of an address
// on the same server.
type request struct {
	method, base, address string
}

// settled is a call with every request that it can send.
type settled struct {
	at       use
	requests []request
}

// requestReader finds the method and address of each HTTP request. It never runs or sends anything.
type requestReader struct {
	functions  map[token.Pos]function
	parameters map[*types.Var]parameter
	assigned   map[*types.Var][]assignment
	names      map[*types.Var]string // Full names, so that equal short names stay apart.
	callers    map[*types.Func][]use
	// A wide call tree has more ways to one request than anybody can visit. What is left open then counts as unknown.
	stepsLeft   int
	callersLeft int
}

// join puts texts one after the other. Each can have several values.
func join(groups ...[][]part) [][]part {
	values := [][]part{nil}
	for _, group := range groups {
		next := [][]part{}
		for _, left := range values {
			for _, right := range group {
				next = append(next, slices.Concat(left, right))
			}
		}
		if len(next) > maxValues {
			return [][]part{{{open: true}}}
		}
		values = next
	}
	return values
}

// Trim across adjacent fixed parts, stopping at unknown text. Prefix/suffix remove only once.
func trimBoundary(value []part, trim func(string) string, right, repeat bool) {
	for step := range len(value) {
		index := step
		if right {
			index = len(value) - 1 - step
		}
		if value[index].open {
			return
		}
		before := value[index].text
		value[index].text = trim(before)
		if value[index].text != "" || !repeat && before != "" {
			return
		}
	}
}

// text returns every text that an expression can have.
func (r *requestReader) text(u *unit, expr ast.Expr, in *scope, depth int) [][]part {
	expr = ast.Unparen(expr)
	if known := u.info.Types[expr].Value; known != nil {
		if known.Kind() == constant.String {
			return [][]part{{{text: constant.StringVal(known)}}}
		}
		return [][]part{{{text: known.ExactString()}}}
	}
	unknown := [][]part{{{text: types.ExprString(expr), open: true}}}
	if r.stepsLeft--; r.stepsLeft < 0 || depth > maxDepth {
		return unknown
	}
	name, _ := expr.(*ast.Ident)
	switch expr := expr.(type) {
	case *ast.BinaryExpr:
		if expr.Op == token.ADD {
			return join(r.text(u, expr.X, in, depth), r.text(u, expr.Y, in, depth))
		}
	case *ast.SelectorExpr:
		name = expr.Sel
	case *ast.CallExpr:
		switch callee := ast.Unparen(expr.Fun).(type) {
		case *ast.Ident:
			name = callee
		case *ast.SelectorExpr:
			name = callee.Sel
		default:
			return unknown
		}
		called, _ := u.info.Uses[name].(*types.Func)
		fixed := func(index int) (string, bool) {
			if index >= len(expr.Args) {
				return "", false
			}
			value := u.info.Types[expr.Args[index]].Value
			if value == nil || value.Kind() != constant.String {
				return "", false
			}
			return constant.StringVal(value), true
		}
		if called != nil && len(expr.Args) > 0 && !expr.Ellipsis.IsValid() {
			switch full := called.FullName(); full {
			case "strings.TrimSpace", "strings.TrimLeft", "strings.TrimPrefix", "strings.TrimRight", "strings.TrimSuffix":
				if cut, ok := fixed(1); full != "strings.TrimSpace" && (!ok || cut != "/") {
					return unknown
				}
				values := r.text(u, expr.Args[0], in, depth)
				for i, value := range values {
					value = slices.Clone(value)
					// Apply transforms only at known boundaries; an open setting retains its identity.
					switch full {
					case "strings.TrimSpace":
						trimBoundary(value, func(s string) string { return strings.TrimLeftFunc(s, unicode.IsSpace) }, false, true)
						trimBoundary(value, func(s string) string { return strings.TrimRightFunc(s, unicode.IsSpace) }, true, true)
					case "strings.TrimLeft":
						trimBoundary(value, func(s string) string { return strings.TrimLeft(s, "/") }, false, true)
					case "strings.TrimRight":
						trimBoundary(value, func(s string) string { return strings.TrimRight(s, "/") }, true, true)
					case "strings.TrimPrefix":
						trimBoundary(value, func(s string) string { return strings.TrimPrefix(s, "/") }, false, false)
					case "strings.TrimSuffix":
						trimBoundary(value, func(s string) string { return strings.TrimSuffix(s, "/") }, true, false)
					}
					values[i] = value
				}
				return values
			case "net/url.PathEscape", "net/url.QueryEscape":
				values := r.text(u, expr.Args[0], in, depth)
				for i, value := range values {
					switch {
					case !slices.ContainsFunc(value, func(piece part) bool { return piece.open }):
						whole := ""
						for _, piece := range value {
							whole += piece.text
						}
						escape := url.PathEscape
						if full == "net/url.QueryEscape" {
							escape = url.QueryEscape
						}
						values[i] = []part{{text: escape(whole)}}
					case len(value) > 1:
						values[i] = unknown[0]
					}
				}
				return values
			case "fmt.Sprintf":
				format, ok := fixed(0)
				if !ok {
					return unknown
				}
				groups, next := [][][]part{}, 1
				for len(format) > 0 {
					before, after, found := strings.Cut(format, "%")
					groups = append(groups, [][]part{{{text: before}}})
					if !found {
						break
					}
					// Skip flags, width and precision up to the letter that ends the verb.
					end := strings.IndexFunc(after, func(letter rune) bool { return letter == '%' || unicode.IsLetter(letter) })
					if end < 0 || strings.ContainsAny(after[:end], "[*") {
						return unknown
					}
					verb := after[:end+1]
					format = after[end+1:]
					if verb == "%" {
						groups = append(groups, [][]part{{{text: "%"}}})
						continue
					}
					if next >= len(expr.Args) {
						return unknown
					}
					if verb == "s" || verb == "v" {
						groups = append(groups, r.text(u, expr.Args[next], in, depth))
					} else {
						groups = append(groups, [][]part{{{text: types.ExprString(expr.Args[next]), open: true}}})
					}
					next++
				}
				return join(groups...)
			}
		}
		if setting, ok := fixed(0); ok && slices.Contains([]string{"Env", "GetString", "Getenv"}, name.Name) {
			return [][]part{{{text: setting, open: true, named: true}}}
		}
		if called == nil {
			return unknown
		}
		declared, ok := r.functions[called.Origin().Pos()]
		if !ok || declared.damaged {
			return unknown
		}
		inner := &scope{use{call: expr, unit: u, callee: called.Origin()}, in}
		values := [][]part{}
		ast.Inspect(declared.decl.Body, func(node ast.Node) bool {
			if result, ok := node.(*ast.ReturnStmt); ok && len(result.Results) == 1 && len(values) <= maxValues {
				for _, value := range r.text(declared.unit, result.Results[0], inner, depth+1) {
					// An empty result only stands for a value that is missing.
					if slices.ContainsFunc(value, func(piece part) bool { return piece.open || piece.text != "" }) {
						values = append(values, value)
					}
				}
			}
			_, nested := node.(*ast.FuncLit)
			return !nested
		})
		if len(values) == 0 || len(values) > maxValues {
			return unknown
		}
		return values
	}
	if name == nil {
		return unknown
	}
	variable, ok := u.info.Uses[name].(*types.Var)
	if !ok {
		return unknown
	}
	variable = variable.Origin()
	if full := r.names[variable]; full != "" {
		unknown[0][0].text, unknown[0][0].named = full, true
	}
	// Adding a query later does not change where a request goes.
	sources := slices.DeleteFunc(slices.Clone(r.assigned[variable]), func(entry assignment) bool {
		return entry.adds && !slices.ContainsFunc(r.text(entry.unit, entry.value, in, depth+1), func(value []part) bool {
			return len(value) == 0 || value[0].open || !strings.HasPrefix(value[0].text, "?") && !strings.HasPrefix(value[0].text, "&")
		})
	})
	receives, isParameter := r.parameters[variable]
	if isParameter && len(sources) == 0 {
		for at := in; at != nil; at = at.outer {
			if at.use.callee == receives.function {
				if receives.index >= len(at.use.call.Args) {
					return unknown
				}
				return r.text(at.use.unit, at.use.call.Args[receives.index], at.outer, depth+1)
			}
		}
		unknown[0][0].given = variable
		return unknown
	}
	if !isParameter && len(sources) == 1 && sources[0].value != nil && !sources[0].adds {
		values := r.text(sources[0].unit, sources[0].value, in, depth+1)
		if len(values) == 1 && len(values[0]) == 1 && values[0][0].open && !values[0][0].named {
			return unknown
		}
		return values
	}
	return unknown
}

var addressForm = regexp.MustCompile(`^(\x00|(?i:https?)://[^/?#\x00]+)?(/(?:[^/?#][^?#]*)?)`)

// settle finds the place that settles a request. chain starts with the call that sends it, followed by callers from the
// inside out. A caller counts only when it adds fixed text to the address or the method.
func (r *requestReader) settle(sends sender, chain []use) []settled {
	var in *scope
	for _, caller := range slices.Backward(chain[1:]) {
		in = &scope{caller, in}
	}
	r.stepsLeft = 500
	methods := [][]part{{{text: sends.method}}}
	if sends.method == "" {
		methods = r.text(chain[0].unit, chain[0].call.Args[sends.methodAt], in, 0)
	}
	addresses := r.text(chain[0].unit, chain[0].call.Args[sends.urlAt], in, 0)

	own := settled{at: chain[len(chain)-1]}
	for _, address := range addresses {
		// Open parts become a character that no address contains.
		whole, first := "", ""
		for _, piece := range address {
			if !piece.open {
				whole += strings.ReplaceAll(piece.text, "\x00", "")
				continue
			}
			if whole == "" {
				first = piece.text
			}
			whole += "\x00"
		}
		found := request{}
		if match := addressForm.FindStringSubmatch(whole); match != nil {
			found.base, found.address = match[1], match[2]
			for strings.Contains(found.address, "\x00\x00") {
				found.address = strings.ReplaceAll(found.address, "\x00\x00", "\x00")
			}
			found.address = strings.ReplaceAll(found.address, "\x00", "{}")
			if found.base == "\x00" {
				found.base = first
			} else if scheme, host, ok := strings.Cut(found.base, "://"); ok {
				// An address in the source can hold a password, which must not reach the map.
				found.base = strings.ToLower(scheme + "://" + host[strings.LastIndex(host, "@")+1:])
			}
		}
		// An address needs some fixed text of its own, otherwise it would fit almost any route.
		if len(found.base) > 200 || len(found.address) > 2000 || strings.ContainsFunc(found.base, func(letter rune) bool { return !unicode.IsPrint(letter) }) ||
			!slices.ContainsFunc(strings.Split(found.address, "/"), func(piece string) bool { return piece != "" && !strings.Contains(piece, "{}") }) {
			found = request{}
		}
		for _, method := range methods {
			found.method = "GET" // The standard package uses GET for an empty method.
			if len(method) > 0 && (method[0].open || method[0].text != "") {
				found.method = strings.ToUpper(method[0].text)
			}
			if len(method) > 1 || len(method) == 1 && method[0].open ||
				!slices.Contains([]string{"DELETE", "GET", "HEAD", "OPTIONS", "PATCH", "POST", "PUT"}, found.method) {
				found.method = ""
			}
			if !slices.Contains(own.requests, found) {
				own.requests = append(own.requests, found)
			}
		}
	}

	var wrapper *types.Func
	for _, piece := range slices.Concat(slices.Concat(methods...), slices.Concat(addresses...)) {
		if piece.given != nil && wrapper == nil {
			wrapper = r.parameters[piece.given].function
		}
	}
	above, adds := []settled{}, false
	if wrapper != nil && len(chain) <= maxDepth {
		for _, caller := range r.callers[wrapper] {
			if r.callersLeft <= 0 || slices.ContainsFunc(chain, func(other use) bool { return other.call == caller.call }) {
				continue
			}
			r.callersLeft--
			for _, entry := range r.settle(sends, append(slices.Clone(chain), caller)) {
				above = append(above, entry)
				adds = adds || slices.ContainsFunc(entry.requests, func(found request) bool { return !slices.Contains(own.requests, found) })
			}
		}
	}
	if adds {
		return above
	}
	return []settled{own}
}
