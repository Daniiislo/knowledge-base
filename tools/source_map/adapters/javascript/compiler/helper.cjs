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
        declarations: [], members: [], sites: [], diagnostics: [], modules: [] };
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

// Only compiler-proved, in-scope targets become edges. A local parse/type error blocks that site.
for (const virtual of sources.keys()) {
    const file = program.getSourceFile(virtual);
    const record = results.get(virtual.slice(virtualRoot.length));
    const byError = [...program.getSyntacticDiagnostics(file), ...program.getSemanticDiagnostics(file)]
        .filter(d => d.category === ts.DiagnosticCategory.Error && d.start !== undefined);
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
        const hasError = byError.some(error => error.start < end &&
            error.start + Math.max(1, error.length || 0) > start);
        let target;
        if (!hasError) {
            target = component ? targetOfComponent(expr) :
                indexes.get(checker.getResolvedSignature(node)?.declaration);
        }
        const [line, column] = position(file, start);
        const count = component ? node.attributes.properties.length : (node.arguments?.length || 0);
        record.sites.push([callerOf(node), name, line, column, count,
            component ? "jsx_component" : construction ? "constructor" : "invocation",
            target || null, target ? null : hasError ? "compiler_diagnostic" : "no_scoped_compiler_target"]);
    });
}
const output = JSON.stringify(Object.fromEntries(results));
if (Buffer.byteLength(output) > 64 * 1024 * 1024) throw new Error("Compiler output limit exceeded");
process.stdout.write(output);
