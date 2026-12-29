'use strict';

// Read compiler packages only from the explicitly selected trusted runtime locations.
// An analyzed repository supplies text, never a filename to open or project to load.
const fs = require('node:fs');
const path = require('node:path');
const [version, vuePath, tsPath] = process.argv.slice(2);
if (version !== '2' && version !== '3') process.exit(2);
const vueManifest = require(path.resolve(path.dirname(vuePath), version === '2' ? 'package.json' : '../package.json'));
if (vueManifest.name !== (version === '2' ? 'vue-template-compiler' : '@vue/compiler-sfc') ||
    vueManifest.version !== (version === '2' ? '2.6.14' : '3.5.13')) process.exit(2);
const compiler = require(vuePath);
const ts = require(tsPath);
if (ts.version !== '5.9.3') process.exit(2);
const files = JSON.parse(fs.readFileSync(0, 'utf8'));

const reservedKeys = new Set([...Object.getOwnPropertyNames(Object.prototype), 'prototype']);
function keyChain(tag) {
  const camel = tag.replace(/-(\w)/g, (_, letter) => letter ? letter.toUpperCase() : '');
  return [...new Set([tag, camel, camel[0]?.toUpperCase() + camel.slice(1)])];
}

function declaredAliasNames(expression) {
  if (!expression) return [];
  const input = expression.trim().replace(/^\((.*)\)$/s, '$1');
  const file = ts.createSourceFile('template-alias.ts', '(' + input + ') => {}',
    ts.ScriptTarget.Latest, false, ts.ScriptKind.TS);
  const node = file.statements[0]?.expression;
  if (file.parseDiagnostics.length || file.statements.length !== 1 || !node || !ts.isArrowFunction(node)) return null;
  const names = [], work = node.parameters.map(param => param.name);
  while (work.length) {
    const pattern = work.pop();
    if (ts.isIdentifier(pattern)) names.push(pattern.text);
    else if (ts.isObjectBindingPattern(pattern) || ts.isArrayBindingPattern(pattern)) {
      for (const member of pattern.elements) if (ts.isBindingElement(member)) work.push(member.name);
    } else return null;
  }
  return names;
}

function shadowedNames(parent, expressions) {
  if (!parent) return null;
  if (!expressions.length) return parent;
  const names = new Set(parent);
  for (const expression of expressions) {
    const aliases = declaredAliasNames(expression);
    if (aliases === null) return null;
    for (const alias of aliases) names.add(alias);
  }
  return names;
}
const htmlVoidTags = new Set('area base br col embed hr img input link meta param source track wbr'.split(' '));

function ignorableVue2VoidWarning(warning, block, text, compiled, nodes) {
  const match = typeof warning === 'string' && /^tag <([a-z]+)> has no matching end tag\.$/.exec(warning);
  if (!match || !htmlVoidTags.has(match[1]) || compiled.errors.length !== 0) return false;
  const { start, end, content } = block;
  if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end < start
      || text.slice(start, end) !== content || !/^<\/template\s*>/.test(text.slice(end))) return false;
  const opening = text.lastIndexOf('<template', start);
  if (opening < 0 || !/^<template(?:[\t\r\n ][^<>]*)?>$/.test(text.slice(opening, start))) return false;

  // This Vue 2 SFC warning has no coordinate. Require an official AST node in
  // the verified template and no matching apparent tag anywhere outside it.
  const tag = match[1];
  const outside = new RegExp('<' + tag + '(?=[\\s/>])', 'i');
  return nodes.some(([name, offset]) => name === tag && offset >= start && offset < end)
    && !outside.test(text.slice(0, start)) && !outside.test(text.slice(end));
}

function templateFacts(text) {
  if (version === '2') {
    const parsed = compiler.parseComponent(text, { pad: false, deindent: false });
    const block = parsed.template;
    const errors = parsed.errors?.length || 0;
    if (!block || block.lang && block.lang !== 'html' || block.attrs?.src) {
      return { scripts: [[parsed.script, false]], blocks: listBlocks(parsed), nodes: [], errors };
    }
    const front = block.content.search(/\S/);
    const compiled = compiler.compile(block.content.trim(), { outputSourceRange: true });
    const delta = block.start + Math.max(0, front);
    const work = [[compiled.ast, false]], seen = new Set(), nodes = [];
    while (work.length) {
      const [node, parentConditional] = work.pop();
      if (!node || seen.has(node)) continue;
      seen.add(node);
      if (node.type !== 1 || node.pre || Object.hasOwn(node.attrsMap || {}, 'v-pre')) continue;
      // Vue 2 resolves a literal tag through the component registry, not a template variable.
      // Vue 2 stores `is` and `:is` here even if the written tag looks static.
      const conditional = parentConditional || !!(node.if || node.elseif || node.else || node.for);
      const attrs = Object.keys(node.attrsMap || {});
      const dynamic = Object.hasOwn(node, 'component') || attrs.some(key => key === 'v-bind' || key.startsWith(':[') || key.startsWith('v-bind:['));
      if (typeof node.tag === 'string' && Number.isInteger(node.start))
        nodes.push([node.tag, node.start + delta, new Set(), conditional, dynamic, false]);
      for (const child of [...(node.children || []), ...Object.values(node.scopedSlots || {})]) work.push([child, conditional]);
      for (const branch of node.ifConditions || []) if (branch.block !== node) work.push([branch.block, parentConditional]);
    }
    const ignored = (parsed.errors || [])
      .filter(warning => ignorableVue2VoidWarning(warning, block, text, compiled, nodes)).length;
    return { scripts: [[parsed.script, false]], blocks: listBlocks(parsed), nodes,
      errors: errors + compiled.errors.length - ignored, ignored };
  }

  const { descriptor, errors } = compiler.parse(text, { sourceMap: false });
  const block = descriptor.template;
  const scripts = [[descriptor.script, false], [descriptor.scriptSetup, true]];
  if (!block || block.lang && block.lang !== 'html' || block.src || !block.ast) {
    return { scripts, blocks: listBlocks(descriptor), nodes: [], errors: errors.length };
  }
  const work = [[block.ast, new Set(), false]], nodes = [];
  while (work.length) {
    const [node, inherited, parentConditional] = work.pop();
    const expressions = [];
    let reliable = true;
    for (const directive of node.props || []) {
      if (directive.type !== 7) continue;
      if (directive.name === 'slot' && directive.exp) expressions.push(directive.exp.content);
      if (directive.name === 'for') {
        const parsed = directive.forParseResult;
        if (!parsed || !parsed.value?.content) reliable = false;
        else expressions.push(...[parsed.value, parsed.key, parsed.index].filter(Boolean).map(alias => alias.content));
      }
    }
    const names = reliable ? shadowedNames(inherited, expressions) : null;
    // Vue 3 flags verbatim v-pre children as ordinary HTML rather than components.
    const conditional = parentConditional || (node.props || []).some(prop => prop.type === 7 && ['if','else','else-if','for'].includes(prop.name));
    if (node.type === 1 && node.tagType === 1 && typeof node.tag === 'string')
      nodes.push([node.tag, node.loc.start.offset, names, conditional, node.tag === 'component', true]);
    if (Array.isArray(node.children)) for (const child of node.children) work.push([child, names, conditional]);
  }
  return { scripts, blocks: listBlocks(descriptor), nodes, errors: errors.length };
}


const identifier = node => node && (ts.isIdentifier(node) || ts.isStringLiteral(node)) ? node.text : null;

function listBlocks(descriptor) {
  return [['template', descriptor.template], ['script', descriptor.script], ['script', descriptor.scriptSetup],
    ...(descriptor.styles || []).map(block => ['style', block]),
    ...(descriptor.customBlocks || []).map(block => [block.type, block])].filter(([, block]) => block);
}

function scriptKind(block) {
  if (!block || block.src || Object.hasOwn(block.attrs || {}, 'src') ||
      version === '2' && Object.hasOwn(block.attrs || {}, 'setup')) return undefined;
  const lang = block.lang || block.attrs?.lang || (block.attrs?.type === 'text/babel' ? 'jsx' : 'js');
  return ({js: ts.ScriptKind.JS, jsx: ts.ScriptKind.JSX, ts: ts.ScriptKind.TS, tsx: ts.ScriptKind.TSX})[lang];
}

function startOf(block) {
  return block.start ?? block.loc.start.offset;
}

function blockFacts(kind, block, text) {
  const end = startOf(block);
  const insensitive = text.slice(0, end).toLowerCase();
  const start = insensitive.lastIndexOf('<' + kind.toLowerCase());
  if (start < 0 || !/^[A-Za-z][A-Za-z0-9_.:-]{0,255}$/.test(kind)) return null;
  const tokens = text.slice(start + kind.length + 1, end);
  if (!/^(?:\s+(?:[^<>"']|"[^"]*"|'[^']*')*)?>$/.test(tokens)) return null;
  const status = kind === 'script' && scriptKind(block) === undefined ? 'unsupported_script'
    : kind === 'template' && (block.lang && block.lang !== 'html' || block.src || Object.hasOwn(block.attrs || {}, 'src'))
      ? 'unsupported_template' : 'observed';
  return [kind, start, status];
}

function parseScript(block, name, setup) {
  const kind = scriptKind(block);
  if (kind === undefined) return { imports: [], registrations: null, diagnostic: null };
  const origin = startOf(block);
  const sf = ts.createSourceFile(name, block.content, ts.ScriptTarget.Latest, false, kind);
  if (sf.parseDiagnostics.length) return {
    imports: [], registrations: null, diagnostic: origin + (sf.parseDiagnostics[0].start || 0),
  };
  const imports = [], direct = [], defines = new Set(), vueDefaults = new Set();
  const written = new Set();
  const visit = [sf];
  // Imported bindings are immutable. On malformed source, do not let a write
  // disguised as a component selection make an import look authoritative.
  while (visit.length) {
    const node = visit.pop();
    let target = null;
    if (ts.isBinaryExpression(node) && node.operatorToken.kind >= ts.SyntaxKind.FirstAssignment
        && node.operatorToken.kind <= ts.SyntaxKind.LastAssignment) target = node.left;
    else if (ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node)) {
      if (node.operator === ts.SyntaxKind.PlusPlusToken || node.operator === ts.SyntaxKind.MinusMinusToken) target = node.operand;
    } else if ((ts.isForOfStatement(node) || ts.isForInStatement(node)) && !ts.isVariableDeclarationList(node.initializer)) {
      target = node.initializer;
    }
    if (target) {
      const pending = [target];
      while (pending.length) {
        const part = pending.pop();
        if (ts.isIdentifier(part)) written.add(part.text);
        else if (!ts.isPropertyAccessExpression(part) && !ts.isElementAccessExpression(part))
          ts.forEachChild(part, child => void pending.push(child));
      }
    }
    ts.forEachChild(node, child => void visit.push(child));
  }
  for (const st of sf.statements) {
    if (!ts.isImportDeclaration(st) || !ts.isStringLiteral(st.moduleSpecifier)) continue;
    const clause = st.importClause;
    const spec = st.moduleSpecifier.text;
    const typeOnly = !!clause?.isTypeOnly;
    const defaultNames = [];
    if (!typeOnly && clause?.name) {
      defaultNames.push(clause.name);
      if (spec === 'vue') vueDefaults.add(clause.name.text);
    }
    const named = clause?.namedBindings;
    if (!typeOnly && named && ts.isNamedImports(named)) {
      for (const item of named.elements) {
        if (item.isTypeOnly) continue;
        const imported = (item.propertyName || item.name).text;
        if (imported === 'default') defaultNames.push(item.name);
        if (spec === 'vue' && imported === 'defineComponent') defines.add(item.name.text);
      }
    }
    const binding = !st.attributes && defaultNames.length === 1 && !written.has(defaultNames[0].text)
      ? defaultNames[0] : null;
    imports.push([origin + st.getStart(sf), st.attributes ? null : spec, binding?.text ?? null, typeOnly]);
    if (binding && /^[A-Za-z][A-Za-z0-9_-]{0,255}$/.test(binding.text))
      direct.push([binding.text, binding.text, origin + binding.getStart(sf)]);
  }
  if (setup) return { imports, registrations: direct, diagnostic: null };
  const parsed = { imports, registrations: null, diagnostic: null };
  const defaults = sf.statements.filter(st => ts.isExportAssignment(st) && !st.isExportEquals);
  if (defaults.length !== 1) return parsed;
  let opts = defaults[0].expression;
  if (ts.isCallExpression(opts) && opts.arguments.length === 1) {
    const fn = opts.expression;
    if ((ts.isIdentifier(fn) && defines.has(fn.text)) ||
        (ts.isPropertyAccessExpression(fn) && fn.name.text === 'extend' &&
         ts.isIdentifier(fn.expression) && vueDefaults.has(fn.expression.text))) opts = opts.arguments[0];
  }
  const unknown = prop => ts.isSpreadAssignment(prop) || prop.name &&
    (ts.isComputedPropertyName(prop.name) || reservedKeys.has(identifier(prop.name)));
  if (!ts.isObjectLiteralExpression(opts) || opts.properties.some(unknown)) return parsed;
  const registries = opts.properties.filter(prop => identifier(prop.name) === 'components');
  if (!registries.length) return { ...parsed, registrations: [] };
  if (registries.length !== 1 || !ts.isPropertyAssignment(registries[0]) ||
      !ts.isObjectLiteralExpression(registries[0].initializer) || registries[0].initializer.properties.some(unknown)) return parsed;
  const registrations = [];
  for (const prop of registries[0].initializer.properties) {
    const key = identifier(prop.name);
    if (!key || !/^[A-Za-z][A-Za-z0-9_-]*$/.test(key)) return parsed;
    const binding = ts.isShorthandPropertyAssignment(prop) ? prop.name.text :
      ts.isPropertyAssignment(prop) && ts.isIdentifier(prop.initializer) ? prop.initializer.text : null;
    registrations.push([key, binding, origin + prop.name.getStart(sf)]);
  }
  return { ...parsed, registrations };
}

function row(name, source) {
  // SFC parsers see the BOM-free text. Wire offsets still refer to the original.
  const bom = source.charCodeAt(0) === 0xfeff ? 1 : 0;
  const text = source.slice(bom);
  const facts = templateFacts(text);
  const blocks = facts.blocks.map(([kind, block]) => blockFacts(kind, block, text)).filter(Boolean);
  blocks.sort((a, b) => a[1] - b[1]);
  const diagnostics = [];
  if (facts.errors || blocks.length !== facts.blocks.length)
    diagnostics.push(['unsupported_vue_sfc_boundary', blocks.find(([kind]) => kind === 'template')?.[1] ?? 0]);
  const scripts = facts.scripts.map(([block, setup]) => parseScript(block, name, setup));
  const imports = [], tags = [], registrations = [];
  let hasRegistrations = false;
  for (const script of scripts) {
    imports.push(...script.imports);
    if (script.diagnostic !== null) diagnostics.push(['unsupported_vue_script_syntax', script.diagnostic]);
    if (script.registrations !== null) {
      hasRegistrations = true;
      registrations.push(...script.registrations);
    }
  }
  const recorded = new Set();
  for (const [tag, offset, names, conditional, dynamic, official] of facts.nodes.sort((a,b) => a[1]-b[1])) {
    if (!/^[A-Za-z][A-Za-z0-9_-]*$/.test(tag) || !text.startsWith('<' + tag, offset) || recorded.has(offset)) continue;
    recorded.add(offset);
    const reason = dynamic ? 'dynamic_component_selector' :
      !names || keyChain(tag).some(key => names.has(key)) ? 'template_local_binding_or_unknown_scope' : null;
    tags.push([tag, offset, conditional, reason, official]);
  }
  return { blocks: blocks.map(([kind, offset, status]) => [kind, offset + bom, status]),
    imports: imports.map(([offset, ...rest]) => [offset + bom, ...rest]),
    registrations: hasRegistrations ? registrations.map(([key, binding, offset]) => [key, binding, offset + bom]) : null,
    tags: tags.map(([tag, offset, ...rest]) => [tag, offset + bom, ...rest]),
    diagnostics: diagnostics.map(([reason, offset]) => [reason, offset + bom]) };
}

const output = Object.create(null);
for (const [name, text] of Object.entries(files)) output[name] = row(name, text);
process.stdout.write(JSON.stringify(output));
