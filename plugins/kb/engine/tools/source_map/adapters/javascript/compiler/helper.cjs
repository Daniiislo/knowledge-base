"use strict";

// The compiler sees only virtual files supplied by KB and the pinned compiler's own lib files.
const fs = require("node:fs");
const path = require("node:path");
const compiler = process.argv[2];
const ts = require(compiler);
const virtualRoot = "/kb-input/";
const libraryRoot = "/kb-lib/";
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const sources = new Map(Object.entries(input).map(([key, text]) => [virtualRoot + key, text]));
const libraries = new Map();
for (const name of fs.readdirSync(path.dirname(compiler))) {
    if (/^lib(?:\.[a-z0-9.]+)?\.d\.ts$/i.test(name)) {
        libraries.set(libraryRoot + name, fs.readFileSync(path.join(path.dirname(compiler), name), "utf8"));
    }
}
const all = new Map([...libraries, ...sources]);
const directories = new Set(["/"]);
for (const name of all.keys()) {
    let dir = path.posix.dirname(name);
    while (!directories.has(dir)) {
        directories.add(dir);
        dir = path.posix.dirname(dir);
    }
}
const normalized = name => path.posix.normalize(name.replaceAll("\\", "/"));
const textFor = name => all.get(normalized(name));
const options = {
    allowJs: true, checkJs: true, noEmit: true, skipLibCheck: true, types: [],
    jsx: ts.JsxEmit.Preserve, target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext,
    moduleResolution: ts.ModuleResolutionKind.Bundler, useDefineForClassFields: true,
};
const host = {
    getSourceFile(name, version) {
        const content = textFor(name);
        return content === undefined ? undefined : ts.createSourceFile(name, content, version, true);
    },
    getDefaultLibFileName: opts => libraryRoot + ts.getDefaultLibFileName(opts),
    getDefaultLibLocation: () => libraryRoot,
    getCurrentDirectory: () => virtualRoot,
    getCanonicalFileName: normalized,
    useCaseSensitiveFileNames: () => true,
    getNewLine: () => "\n",
    fileExists: name => textFor(name) !== undefined,
    readFile: textFor,
    directoryExists: name => directories.has(normalized(name)),
    getDirectories: () => [],
    realpath: normalized,
    writeFile() { throw new Error("Emission is disabled"); },
};
const program = ts.createProgram([...sources.keys()], options, host);
const checker = program.getTypeChecker();
const results = new Map();
const indexes = new Map();

function position(file, offset) {
    const { line, character } = file.getLineAndCharacterOfPosition(offset);
    return [line + 1, Buffer.byteLength(file.text.slice(offset - character, offset)) + 1];
}

function identifier(node) {
    return node && (ts.isIdentifier(node) || ts.isPrivateIdentifier(node)) ? node.text : null;
}

function defaultName(node) {
    return ts.getCombinedModifierFlags(node) & ts.ModifierFlags.Default ? "default" : null;
}

function declaration(node) {
    if (ts.isClassDeclaration(node) || ts.isClassExpression(node))
        return ["class", identifier(node.name) || defaultName(node)];
    if (ts.isFunctionDeclaration(node))
        return ["function", identifier(node.name) || defaultName(node)];
    if (ts.isArrowFunction(node) || ts.isFunctionExpression(node)) {
        // Preserve real executable scopes without inventing a callable symbol for callbacks.
        const parent = node.parent;
        const defaultExport = ts.isExportAssignment(parent) && !parent.isExportEquals;
        const property = ts.isPropertyAssignment(parent) || ts.isPropertyDeclaration(parent)
            ? identifier(parent.name) : null;
        return ["function", defaultExport ? "default" : identifier(node.name) || property || "<anonymous>"];
    }
    if (ts.isMethodDeclaration(node) || ts.isMethodSignature(node))
        return ["method", identifier(node.name)];
    if (ts.isConstructorDeclaration(node))
        return ["constructor", "constructor"];
    if (ts.isInterfaceDeclaration(node))
        return ["interface", identifier(node.name)];
    if (ts.isEnumDeclaration(node))
        return ["enum", identifier(node.name)];
    if (ts.isEnumMember(node))
        return ["enum_member", identifier(node.name)];
    if (ts.isModuleDeclaration(node))
        return ["namespace", identifier(node.name)];
    if (ts.isTypeAliasDeclaration(node))
        return ["type_alias", identifier(node.name)];
    if (ts.isPropertySignature(node) || ts.isPropertyDeclaration(node))
        return [ts.isPropertySignature(node) ? "property" : "field", identifier(node.name)];
    if (ts.isBindingElement(node))
        return ["variable", identifier(node.name)];
    if (ts.isVariableDeclaration(node)) {
        const expr = node.initializer;
        if (expr && (ts.isArrowFunction(expr) || ts.isFunctionExpression(expr) || ts.isCallExpression(expr)))
            return ["function", identifier(node.name)];
        if (expr && ts.isClassExpression(expr))
            return ["class", identifier(node.name)];
        return ["variable", identifier(node.name)];
    }
    return null;
}

function visit(node, fn) {
    fn(node);
    ts.forEachChild(node, child => visit(child, fn));
}

// First index declarations throughout the approved batch so targets can cross files.
for (const virtual of sources.keys()) {
    const file = program.getSourceFile(virtual);
    const relative = virtual.slice(virtualRoot.length);
    const record = { language: /\.(?:ts|tsx|mts|cts)$/i.test(relative) ? "typescript" : "javascript",
        declarations: [], members: [], sites: [], diagnostics: [], modules: [], requests: [] };
    results.set(relative, record);
    const syntaxErrors = program.getSyntacticDiagnostics(file);
    for (const error of syntaxErrors) {
        record.diagnostics.push(position(file, error.start ?? 0));
    }
    visit(file, node => {
        if (indexes.has(node)) return;
        const entry = declaration(node);
        if (!entry || !entry[1]) return;
        const [kind, name] = entry;
        const index = record.declarations.length;
        const line = position(file, (node.name || node).getStart(file))[0];
        const target = file.isDeclarationFile ? [relative, index, "declaration_only"] : [relative, index];
        record.declarations.push([kind, name, line]);
        indexes.set(node, target);
        if (ts.isVariableDeclaration(node) && node.initializer &&
            (ts.isArrowFunction(node.initializer) || ts.isFunctionExpression(node.initializer) ||
             ts.isClassExpression(node.initializer))) indexes.set(node.initializer, target);
        const parent = indexes.get(node.parent);
        if (parent && ["method", "constructor", "property", "field", "enum_member"].includes(kind))
            record.members.push([parent[1], index, kind === "constructor" || kind === "enum_member" ? "defines" : kind]);
    });
}

function targetOfComponent(node) {
    let symbol = checker.getSymbolAtLocation(node);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    if (!symbol) return undefined;
    if (symbol.valueDeclaration && indexes.has(symbol.valueDeclaration))
        return indexes.get(symbol.valueDeclaration);
    const targets = (symbol.declarations || []).map(item => indexes.get(item)).filter(Boolean);
    return targets.length === 1 ? targets[0] : undefined;
}

function callerOf(node) {
    for (let parent = node.parent; parent; parent = parent.parent) {
        if (indexes.has(parent) && !ts.isVariableDeclaration(parent)) {
            const [file, index] = indexes.get(parent);
            const kind = results.get(file).declarations[index][0];
            if (kind === "function" || kind === "method" || kind === "constructor") return index;
        }
    }
    return null;
}

function callName(expr) {
    if (ts.isPropertyAccessExpression(expr))
        return identifier(expr.name);
    return identifier(expr);
}

// Only compiler-proved, in-scope targets become edges. A local parse/type error blocks a call. A component is found by its
// name, so only a parse error blocks it: without the types of React, every component with content has a type error.
for (const virtual of sources.keys()) {
    const file = program.getSourceFile(virtual);
    const record = results.get(virtual.slice(virtualRoot.length));
    const [byParser, byChecker] = [program.getSyntacticDiagnostics(file), program.getSemanticDiagnostics(file)].map(found =>
        found.filter(d => d.category === ts.DiagnosticCategory.Error && d.start !== undefined));
    for (const statement of file.statements) {
        if (!(ts.isImportDeclaration(statement) || ts.isExportDeclaration(statement))) continue;
        const specifier = statement.moduleSpecifier;
        if (!specifier || !ts.isStringLiteral(specifier) ||
            !/^\.{1,2}\/[\w./@-]{1,240}$/.test(specifier.text)) continue;
        const module = checker.getSymbolAtLocation(specifier);
        const files = (module?.declarations || []).filter(item => ts.isSourceFile(item) && sources.has(item.fileName));
        const target = files.length === 1 ? files[0].fileName.slice(virtualRoot.length) : null;
        const [line, column] = position(file, specifier.getStart(file));
        const typeOnly = Boolean(statement.importClause?.isTypeOnly || statement.isTypeOnly);
        record.modules.push([specifier.text, line, column,
            ts.isImportDeclaration(statement) ? "import" : "reexport", target, typeOnly]);
    }
    visit(file, node => {
        const component = ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node);
        const construction = ts.isNewExpression(node);
        if (!component && !construction && !ts.isCallExpression(node)) return;
        const expr = component ? node.tagName : node.expression;
        const name = callName(expr);
        if (!name || (component && ts.isIdentifier(expr) && /^[a-z]/.test(name))) return;
        const start = expr.getStart(file);
        const end = component ? expr.end : node.end;
        const hasError = (component ? byParser : [...byParser, ...byChecker]).some(error => error.start < end &&
            error.start + Math.max(1, error.length || 0) > start);
        let target;
        if (!hasError) {
            target = component ? targetOfComponent(expr) :
                indexes.get(checker.getResolvedSignature(node)?.declaration);
            // Without the types of React, a function that useCallback keeps has no type. Follow its name to that function,
            // also through the object that a hook returns.
            let symbol = target || component || construction ? undefined
                : checker.getSymbolAtLocation(ts.isPropertyAccessExpression(expr) ? expr.name : expr);
            for (let step = 0; symbol && !target && step < 8; step++) {
                if (symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
                const found = symbol.valueDeclaration;
                symbol = undefined;
                if (!found || !sources.has(found.getSourceFile().fileName)) break;
                let value;
                if (ts.isFunctionDeclaration(found)) target = indexes.get(found);
                else if (ts.isShorthandPropertyAssignment(found)) symbol = checker.getShorthandAssignmentValueSymbol(found);
                else if (ts.isPropertyAssignment(found)) value = found.initializer;
                else if (ts.isBindingElement(found) && !found.initializer && !found.dotDotDotToken &&
                    ts.isObjectBindingPattern(found.parent) && ts.isVariableDeclaration(found.parent.parent) &&
                    found.parent.parent.initializer && ts.getCombinedNodeFlags(found) & ts.NodeFlags.Const)
                    symbol = checker.getTypeAtLocation(found.parent.parent.initializer)
                        .getProperty((found.propertyName ?? found.name).text);
                else if (ts.isVariableDeclaration(found) && ts.getCombinedNodeFlags(found) & ts.NodeFlags.Const)
                    value = found.initializer;
                while (value && (ts.isParenthesizedExpression(value) || ts.isAsExpression(value))) value = value.expression;
                if (value && ts.isCallExpression(value) && value.arguments.length) {
                    const callee = value.expression;
                    let origin = checker.getSymbolAtLocation(ts.isPropertyAccessExpression(callee) ? callee.expression : callee)?.declarations?.[0];
                    const imported = ts.isPropertyAccessExpression(callee) ? callee.name.text
                        : origin && ts.isImportSpecifier(origin) ? (origin.propertyName ?? origin.name).text : null;
                    while (origin && !ts.isImportDeclaration(origin)) origin = origin.parent;
                    if (imported !== "useCallback" || origin?.moduleSpecifier.text !== "react") break;
                    value = value.arguments[0];
                    if (ts.isArrowFunction(value) || ts.isFunctionExpression(value)) target = indexes.get(found);
                }
                if (value && ts.isIdentifier(value)) symbol = checker.getSymbolAtLocation(value);
            }
        }
        const [line, column] = position(file, start);
        const count = component ? node.attributes.properties.length : (node.arguments?.length || 0);
        record.sites.push([callerOf(node), name, line, column, count,
            component ? "jsx_component" : construction ? "constructor" : "invocation",
            target || null, target ? null : hasError ? "compiler_diagnostic" : "no_scoped_compiler_target"]);
    });
}
// Read the HTTP requests that the code sends. A value is a list of parts: fixed text, { hole } for text that is known
// only at run time, { parameter } of a function around the request, or SPLIT between the address and the method.
// `when` holds how each condition went, so that one condition never gives two answers within one request.
const SPLIT = { split: true };
const BASE_SPLIT = { baseSplit: true };
const VERBS = ["delete", "get", "head", "options", "patch", "post", "put"];
const MAX_VALUES = 16;
const MAX_DEPTH = 8;
// A wide call tree has more ways to one request than anybody can visit. What is left open then counts as unknown.
let definitionsLeft = 0;
let callersLeft = 200_000;
const fixed = text => [{ parts: [text], when: {} }];
const callersOf = new Map();
const assigned = new Set();
const sent = [];

function unwrap(node) {
    while (node && (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isNonNullExpression(node) ||
        ts.isSatisfiesExpression(node))) node = node.expression;
    return node;
}

// Name an expression by its text and the function around it, because the same text can mean something else elsewhere.
function scoped(node) {
    let scope = node.parent;
    while (scope && !ts.isFunctionLike(scope)) scope = scope.parent;
    return [node.getSourceFile().fileName, scope ? scope.pos : -1, node.getText()].join(":");
}

function combine(groups) {
    let values = [{ parts: [], when: {} }];
    for (const group of groups) {
        values = values.flatMap(left => group
            .filter(right => Object.keys(right.when).every(key => !(key in left.when) || left.when[key] === right.when[key]))
            .map(right => ({ parts: [...left.parts, ...right.parts], when: { ...left.when, ...right.when } })));
        if (values.length > MAX_VALUES) return [{ parts: [{ hole: "" }], when: {} }];
    }
    return values;
}

// Without a definition to follow, the type can still limit a value to a few fixed texts.
function byType(node) {
    const type = checker.getTypeAtLocation(node);
    const types = type.isUnion() ? type.types : [type];
    return types.length <= MAX_VALUES && types.every(item => item.isStringLiteral())
        ? types.map(item => ({ parts: [item.value], when: types.length > 1 ? { [scoped(node)]: item.value } : {} }))
        : [{ parts: [{ hole: node.getText().replace(/\s+/g, " ") }], when: {} }];
}

function definition(node) {
    let symbol = ts.isShorthandPropertyAssignment(node.parent) && node.parent.name === node
        ? checker.getShorthandAssignmentValueSymbol(node.parent) : checker.getSymbolAtLocation(node);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    const found = symbol?.valueDeclaration;
    return found && !assigned.has(found) && sources.has(found.getSourceFile().fileName) ? found : undefined;
}

function evaluate(node, depth) {
    node = unwrap(node);
    if (ts.isStringLiteralLike(node) || ts.isNumericLiteral(node)) return fixed(node.text);
    if (ts.isTemplateExpression(node))
        return combine([fixed(node.head.text), ...node.templateSpans.flatMap(span =>
            [evaluate(span.expression, depth), fixed(span.literal.text)])]);
    if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken)
        return combine([evaluate(node.left, depth), evaluate(node.right, depth)]);
    if (ts.isBinaryExpression(node) &&
        [ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(node.operatorToken.kind)) {
        // An empty fallback only stands for a value that is missing, so it is not an address of its own.
        return [...evaluate(node.left, depth), ...evaluate(node.right, depth)
            .filter(value => value.parts.some(part => part !== ""))];
    }
    if (ts.isConditionalExpression(node)) {
        let test = unwrap(node.condition);
        let result = true;
        while (ts.isPrefixUnaryExpression(test) && test.operator === ts.SyntaxKind.ExclamationToken) {
            test = unwrap(test.operand);
            result = !result;
        }
        return [[node.whenTrue, result], [node.whenFalse, !result]].flatMap(([branch, went]) =>
            combine([[{ parts: [], when: { [scoped(test)]: went } }], evaluate(branch, depth)]));
    }
    const follow = depth < MAX_DEPTH && definitionsLeft > 0;
    if (follow && ts.isIdentifier(node)) {
        definitionsLeft -= 1;
        const found = definition(node);
        if (found && ts.isParameter(found) && !found.dotDotDotToken) return [{ parts: [{ parameter: found }], when: {} }];
        if (found && ts.isVariableDeclaration(found) && found.initializer && ts.isIdentifier(found.name) &&
            ts.getCombinedNodeFlags(found) & ts.NodeFlags.Const) return evaluate(found.initializer, depth + 1);
    }
    if (follow && ts.isCallExpression(node)) {
        definitionsLeft -= 1;
        const called = checker.getResolvedSignature(node)?.declaration;
        if (called && !sources.has(called.getSourceFile().fileName) && callName(node.expression) === "encodeURIComponent")
            return evaluate(node.arguments[0], depth).map(({ parts, when }) => ({ when, parts:
                parts.every(part => typeof part === "string") ? [encodeURIComponent(parts.join(""))]
                    : parts.length === 1 ? parts : [{ hole: node.getText() }] }));
        // A plain function returns one of its results. An async function or a generator returns something else.
        if (called?.body && !called.asteriskToken && !(ts.getCombinedModifierFlags(called) & ts.ModifierFlags.Async)) {
            const results = [];
            const collect = child => {
                if (ts.isReturnStatement(child) && child.expression) results.push(child.expression);
                if (!ts.isFunctionLike(child)) ts.forEachChild(child, collect);
            };
            if (ts.isBlock(called.body)) collect(called.body);
            else results.push(called.body);
            if (results.length && results.length <= MAX_VALUES)
                return substitute(results.flatMap(result => evaluate(result, depth + 1)), called, node, depth + 1);
        }
    }
    return byType(node);
}

// Replace the parameters of a function by what one call passes for them.
function substitute(values, called, call, depth) {
    const parameters = called.parameters.filter(parameter => parameter.name.getText() !== "this");
    return values.flatMap(value => combine([
        // Each call of a function decides its conditions anew.
        [{ parts: [], when: Object.fromEntries(Object.entries(value.when).map(([key, went]) => [`${call.pos}/${key}`, went])) }],
        ...value.parts.map(part => {
            const position = parameters.indexOf(part.parameter);
            if (position < 0) return [{ parts: [part], when: {} }];
            if (call.arguments.slice(0, position + 1).some(ts.isSpreadElement)) return byType(part.parameter.name);
            const given = call.arguments[position] ?? part.parameter.initializer;
            return given ? evaluate(given, depth) : byType(part.parameter.name);
        })]));
}

// Read one setting of a request. `missing` is the value that the library uses without the setting.
function setting(options, name, missing) {
    let node = unwrap(options);
    if (node && ts.isIdentifier(node)) {
        const found = definition(node);
        if (found?.initializer && ts.isVariableDeclaration(found) &&
            ts.getCombinedNodeFlags(found) & ts.NodeFlags.Const) node = unwrap(found.initializer);
    }
    if (!node) return missing;
    if (!ts.isObjectLiteralExpression(node)) return byType(options);
    // Without a readable name, an entry can be any setting.
    const names = node.properties.map(item => !item.name ? null
        : ts.isStringLiteralLike(item.name) ? item.name.text : identifier(item.name));
    const position = names.lastIndexOf(name);
    if (names.includes(null, position + 1)) return byType(options);
    if (position < 0) return missing;
    const found = node.properties[position];
    if (assigned.has(found)) return byType(options);
    return ts.isShorthandPropertyAssignment(found) ? evaluate(found.name, 0)
        : ts.isPropertyAssignment(found) ? evaluate(found.initializer, 0) : byType(options);
}

// First learn who calls each function and what is assigned again. A damaged file can hide a part of an address,
// and a test is not a place where the product sends a request.
const readable = [...sources.keys()].filter(name => !/\/(?:__tests__|__mocks__)\/|\.(?:test|spec)\.\w+$/i.test(name))
    .map(name => program.getSourceFile(name))
    .filter(file => !program.getSyntacticDiagnostics(file).length);
for (const file of readable) {
    visit(file, node => {
        if (ts.isBinaryExpression(node) && node.operatorToken.kind >= ts.SyntaxKind.FirstAssignment &&
            node.operatorToken.kind <= ts.SyntaxKind.LastAssignment) {
            if (ts.isElementAccessExpression(node.left)) {
                // A computed key can change any property it might name. Invalidate all properties
                // for an unknown key rather than keeping stale URL or method initializers.
                const object = checker.getTypeAtLocation(node.left.expression);
                const key = checker.getTypeAtLocation(node.left.argumentExpression);
                const keys = key.isUnion() ? key.types : [key];
                const properties = keys.every(item => item.isStringLiteral() || item.isNumberLiteral())
                    ? keys.map(item => checker.getPropertyOfType(object, String(item.value)))
                    : checker.getPropertiesOfType(object);
                for (const property of properties) assigned.add(property?.valueDeclaration);
            } else assigned.add(checker.getSymbolAtLocation(
                ts.isPropertyAccessExpression(node.left) ? node.left.name : node.left)?.valueDeclaration);
        }
        const called = ts.isCallExpression(node) && checker.getResolvedSignature(node)?.declaration;
        if (called && !callersOf.has(called)) callersOf.set(called, []);
        if (called) callersOf.get(called).push(node);
    });
}
for (const file of readable) {
    visit(file, node => {
        if (!ts.isCallExpression(node)) return;
        const target = unwrap(node.expression);
        const member = ts.isPropertyAccessExpression(target) ? target.name.text : null;
        const owner = member ? unwrap(target.expression) : target;
        if (!ts.isIdentifier(owner)) return;
        const origins = checker.getSymbolAtLocation(owner)?.declarations ?? [];
        const [first, second] = node.arguments;
        definitionsLeft = 500;
        // The name must come from the browser or the package, not from the project.
        if ((member ?? owner.text) === "fetch" && (!member || ["window", "globalThis", "self"].includes(owner.text)) &&
            !origins.some(item => sources.has(item.getSourceFile().fileName)) && first) {
            sent.push([node, [evaluate(first, 0), setting(second, "method", fixed("get"))]]);
        } else if (origins.some(item => {
            while (item && !ts.isImportDeclaration(item)) item = item.parent;
            return item?.moduleSpecifier.text === "axios";
        }) && first && (!member || member === "request" || VERBS.includes(member))) {
            let shape = unwrap(first);
            if (ts.isIdentifier(shape)) shape = unwrap(definition(shape)?.initializer);
            const only = !VERBS.includes(member) && shape && ts.isObjectLiteralExpression(shape);
            const options = only ? first : ["patch", "post", "put"].includes(member) ? node.arguments[2] : second;
            const address = only ? setting(first, "url", fixed("")) : evaluate(first, 0);
            // Without any text, the only argument can also be an object with the settings.
            const plain = only || second || address.every(value => value.parts.some(part => typeof part === "string"));
            sent.push([node, [setting(options, "baseURL", fixed("")), address, VERBS.includes(member) ? fixed(member)
                : plain ? setting(options, "method", fixed("get")) : byType(first)]]);
        }
    });
}

// Then find the place that settles each request. A caller counts only when it adds fixed text to the address or method.
function settle(values, call, chain) {
    const rows = new Map();
    for (const { parts } of values.flatMap(value => combine(value.parts.map(part =>
        part.parameter ? byType(part.parameter.name) : [{ parts: [part], when: {} }])))) {
        const split = parts.indexOf(SPLIT);
        const verb = parts.slice(split + 1).map(part => part.hole === undefined ? part : "?").join("").toLowerCase();
        // Holes become a character that no source text of an address contains.
        const holes = [];
        const render = values => values.map(part =>
            part.hole === undefined ? part.replaceAll("\0", "") : (holes.push(part.hole), "\0")).join("");
        const addressParts = parts.slice(0, Math.max(split, 0));
        const boundary = addressParts.indexOf(BASE_SPLIT);
        let text;
        if (boundary < 0) text = render(addressParts);
        else {
            // Keep the boundary through wrapper substitution: Axios joins relative URLs with one slash,
            // while an absolute URL ignores baseURL. Unknown parts stay unknown.
            const baseParts = addressParts.slice(0, boundary);
            const urlParts = addressParts.slice(boundary + 1);
            let start = "";
            for (const part of urlParts) {
                if (typeof part !== "string") break;
                start += part;
            }
            const absolute = /^(?:[a-z][a-z\d+.-]*:)?\/\//i.test(start);
            if (absolute) text = render(urlParts);
            else {
                const base = render(baseParts), url = render(urlParts);
                text = base && url ? base.replace(/\/+$/, "") + "/" + url.replace(/^\/+/, "") : base || url;
            }
        }
        const [, start, rest] = /^(\0|https?:\/\/[^/?#\0]+)?(\/(?!\/)[^?#]*)/i.exec(text) ?? [];
        const address = rest?.replace(/\0+/g, "{}");
        // An address in the source can hold a password, which must not reach the map.
        const base = start === "\0" ? holes[0] : (start ?? "").replace(/\/\/.*@/, "//").toLowerCase();
        // An address needs some fixed text of its own, otherwise it would fit almost any route.
        // A person has to copy the base, so one with invisible characters is as good as unknown.
        const known = base.length <= 200 && address?.length <= 2000 && !/\p{C}/u.test(base) &&
            address.split("/").some(part => part && !part.includes("{}"));
        const row = [VERBS.includes(verb) ? verb.toUpperCase() : null, known ? base : null, known ? address : null];
        rows.set(JSON.stringify(row), row);
    }
    const wrapper = values.flatMap(value => value.parts).find(part => part.parameter)?.parameter.parent;
    const callers = chain.length < MAX_DEPTH && callersLeft > 0
        ? (callersOf.get(wrapper) ?? []).filter(caller => !chain.includes(caller)) : [];
    const above = callers.flatMap(caller => {
        callersLeft -= 1;
        definitionsLeft = 500;
        return settle(substitute(values, wrapper, caller, 0), caller, [...chain, caller]);
    });
    return above.some(([, settled]) => [...settled.keys()].some(key => !rows.has(key))) ? above : [[call, rows]];
}
const found = new Map();
for (const [node, groups] of sent) {
    const method = groups.pop();
    const address = groups.length === 2 ? [groups[0], [{ parts: [BASE_SPLIT], when: {} }], groups[1]] : groups;
    for (const [call, rows] of settle(combine([...address, [{ parts: [SPLIT], when: {} }], method]), node, [node]))
        found.set(call, new Map([...(found.get(call) ?? []), ...rows]));
}
for (const [call, rows] of found) {
    const file = call.getSourceFile();
    const record = results.get(file.fileName.slice(virtualRoot.length));
    const [line, column] = position(file, unwrap(call.expression).getStart(file));
    for (const row of rows.values()) record.requests.push([callerOf(call), line, column, ...row, rows.size > 1]);
}
for (const record of results.values())
    record.requests.sort((a, b) => a[1] - b[1] || a[2] - b[2] || (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1));

const output = JSON.stringify(Object.fromEntries(results));
if (Buffer.byteLength(output) > 64 * 1024 * 1024) throw new Error("Compiler output limit exceeded");
process.stdout.write(output);
