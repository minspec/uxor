"""Unit and adversarial prove-red tests for tools/lib/js_ast.py.

Run: python3 -I -B -m unittest tools/tests/test_js_ast.py
"""

import unittest

from tools.lib.js_ast import (
    JsSyntaxError,
    decode_js_ident,
    decode_js_string,
    decode_js_template,
    extract_controller_surface,
    extract_declared_names,
    extract_exported_declaration_names,
    extract_js_surface,
    extract_module_exports_surface,
    extract_module_specifiers,
    lex_js,
    scan_js_sinks,
    tokenize_js,
)


class JsAstLexerTest(unittest.TestCase):
    def test_lexes_numbers_private_identifiers_punctuators_and_exact_positions(self) -> None:
        source = (
            "const n = 0x1f_a0n + 0b1010_01 + 0o755 + 1_000.25e-2 + .5;\n"
            "const opt = a?.b ??= c >>>= 1;\n"
            "const cond = flag?.5:1;\n"
            "class C { #secret = 42; }\n"
        )
        tokens, pairs = lex_js(source)
        by_val = [(t.kind, t.value, t.line, t.col) for t in tokens]
        self.assertIn(("number", "0x1f_a0n", 1, 11), by_val)
        self.assertIn(("number", "0b1010_01", 1, 22), by_val)
        self.assertIn(("number", "0o755", 1, 34), by_val)
        self.assertIn(("number", "1_000.25e-2", 1, 42), by_val)
        self.assertIn(("number", ".5", 1, 56), by_val)
        self.assertIn(("punct", "?.", 2, 14), by_val)
        self.assertIn(("punct", "??=", 2, 18), by_val)
        self.assertIn(("punct", ">>>=", 2, 24), by_val)
        # ES2022 lookahead: `flag?.5:1` is `?` followed by `.5`, NOT optional chaining `?.`
        self.assertIn(("punct", "?", 3, 18), by_val)
        self.assertIn(("number", ".5", 3, 19), by_val)
        self.assertIn(("private", "#secret", 4, 11), by_val)
        open_brace = next(i for i, t in enumerate(tokens) if t.value == "{")
        close_brace = next(i for i, t in enumerate(tokens) if t.value == "}")
        self.assertEqual(pairs[open_brace], close_brace)

    def test_disambiguates_regex_literals_vs_division_including_control_headers_and_char_classes(self) -> None:
        source = "\n".join(
            [
                r"const r1 = /import 'fake' \/\/[\/'\"`]/gi;",
                "const d = a / b / c;",
                "const d2 = (a + b) / 2;",
                "if (cond) /abc\\/def/.test(s);",
                "if /* comment */ (cond) /xyz/u.test(s);",
                "function f() { return /eval\\(x\\)/m; }",
                "const d3 = arr[0] / 2;",
                "const d4 = x++ / 2;",
                "const ratio = width! / height;",
                "if (!/foo/.test(s)) { bar(); }",
                "const n = { valueOf() { return 4; } } / 2;",
                "if (cond) { sideEffect(); } /after-block/.test(s);",
                "const m = (function () { return 6; }) / 2;",
                "const k = function () { return 8; } / 2;",
                "const t = cond ? a : { valueOf() { return 10; } } / 2;",
                "blk: { sideEffect(); } /after-label/.test(s);",
            ]
        )
        tokens = tokenize_js(source)
        regexes = [(t.line, t.value) for t in tokens if t.kind == "regex"]
        divisions = [(t.line, t.value) for t in tokens if t.kind == "punct" and t.value == "/"]
        self.assertEqual(
            regexes,
            [
                (1, r"/import 'fake' \/\/[\/'\"`]/gi"),
                (4, r"/abc\/def/"),
                (5, "/xyz/u"),
                (6, r"/eval\(x\)/m"),
                (10, "/foo/"),
                (12, "/after-block/"),
                (16, "/after-label/"),
            ],
        )
        self.assertEqual(
            divisions,
            [(2, "/"), (2, "/"), (3, "/"), (7, "/"), (8, "/"), (9, "/"), (11, "/"), (13, "/"), (14, "/"), (15, "/")],
        )
        # Verify include_comments=True still keeps regex disambiguation identical after `if /* comment */ (cond)`.
        with_comments = tokenize_js(source, include_comments=True)
        self.assertEqual(
            [(t.line, t.value) for t in with_comments if t.kind == "regex"],
            regexes,
        )
        self.assertTrue(any(t.kind == "comment" and t.value == "/* comment */" for t in with_comments))

    def test_lexes_nested_template_literals_with_embedded_objects_and_expressions(self) -> None:
        source = "const s = `hello ${ { a: 1 }.a + `nested ${inner + 2}` } world`;\n"
        tokens, _pairs = lex_js(source)
        kinds_vals = [(t.kind, t.value) for t in tokens]
        self.assertIn(("template_head", "`hello ${"), kinds_vals)
        self.assertIn(("template_head", "`nested ${"), kinds_vals)
        self.assertIn(("ident", "inner"), kinds_vals)
        self.assertIn(("template_tail", "}`"), kinds_vals)
        self.assertIn(("template_tail", "} world`"), kinds_vals)

    def test_decodes_js_string_template_and_identifier_escapes(self) -> None:
        self.assertEqual(decode_js_string(r"'inner\x48TML'"), "innerHTML")
        self.assertEqual(decode_js_string(r'"\u0065\u{76}al"'), "eval")
        self.assertEqual(decode_js_string("'a\\\nb'"), "ab")
        self.assertEqual(decode_js_template("`inner\\x48TML`"), "innerHTML")
        self.assertEqual(decode_js_ident(r"ev\u0061l"), "eval")
        self.assertEqual(decode_js_ident(r"inner\u{48}TML"), "innerHTML")

    def test_fails_closed_with_js_syntax_error_and_line_numbers_on_malformed_input(self) -> None:
        cases = (
            ("unterminated single string", "const a = 1;\nconst s = 'unterminated\n", 2),
            ("unterminated double string", 'const s = "no end', 1),
            ("unterminated block comment", "const a = 1;\n/* comment\nstill open", 2),
            ("unterminated template", "const a = 1;\nconst t = `open\nline 3", 2),
            ("unclosed template interpolation", "const t = `a ${b + c", 1),
            ("unclosed paren inside interpolation", "const t = `a ${(b}`;", 1),
            ("unterminated regex", "const r = /abc\n;", 1),
            ("unbalanced closing brace", "function f() { return 1; }}", 1),
            ("unclosed opening bracket", "const a = [1, 2;", 1),
            ("invalid identifier escape", r"const a\uZZZZ = 1;", 1),
        )
        for label, bad_source, expected_line in cases:
            with self.subTest(label=label):
                with self.assertRaises(JsSyntaxError) as ctx:
                    lex_js(bad_source)
                self.assertEqual(ctx.exception.line, expected_line, f"{label}: {ctx.exception}")


class JsAstSinkScannerTest(unittest.TestCase):
    def test_comments_strings_static_templates_regexes_and_declarations_produce_zero_sinks(self) -> None:
        safe_source = "\n".join(
            [
                "// eval(x); el.innerHTML = y; new Function('return 1');",
                "/* el.outerHTML = x; document.write(y); setTimeout('alert(1)', 0); */",
                "const a = 'eval(x)';",
                'const b = "el.innerHTML = x; document.writeln(y)";',
                "const c = `static template: eval(x) new Function('a') el.insertAdjacentHTML('beforeend', x)`;",
                "const r = /el\\.innerHTML\\s*=|eval\\(x\\)|document\\.write\\(/g;",
                "const readOnly = el.innerHTML === '' ? el.outerHTML : frame.srcdoc;",
                "const obj = { innerHTML: 'safe', eval(x) { return x; }, Function(y) { return y; } };",
                "class Safe { eval(x) { return x; } insertAdjacentHTML(a, b) { return a + b; } }",
                "function Function(x) { return x; }",
                "navigator.clipboard.write(items);",
                "setTimeout(() => 'safe string result', 100);",
                "setInterval(async () => this.tick('ok'), 50);",
                "setTimeout(this.close.bind(this, 'done'), 20);",
                "setTimeout(function() { return 'ok'; }, 10);",
                "const { innerHTML = '' } = opts;",
            ]
        )
        self.assertEqual(scan_js_sinks(safe_source), [])

    def test_detects_live_sinks_in_template_interpolations_multiline_brackets_chaining_and_escapes(self) -> None:
        unsafe_source = "\n".join(
            [
                "const a = `result: ${eval(x)}`;",  # line 1
                "const b = `outer ${`inner ${new Function('return 1')()}`}`;",  # line 2
                "el",  # line 3
                "  .innerHTML = html;",  # line 4
                "el['innerHTML'] = html;",  # line 5
                'el["outerHTML"] += html;',  # line 6
                "frame[`srcdoc`] = html;",  # line 7
                "el['inner\\x48TML'] = html;",  # line 8
                "el['inner' + 'HTML'] = html;",  # line 9
                "el?.insertAdjacentHTML('beforeend', html);",  # line 10
                "el.setHTMLUnsafe?.(html);",  # line 11
                "range['createContextualFragment'](html);",  # line 12
                "document.write(html);",  # line 13
                "window.document['writeln'](html);",  # line 14
                "eval",  # line 15
                "  (code);",  # line 16
                "window['eval'](code);",  # line 17
                "globalThis['Function']('return 1')();",  # line 18
                "new Function('return 1');",  # line 19
                "Function('return 1');",  # line 20
                "(0, eval)(code);",  # line 21
                "if (ok) (0, eval)(code);",  # line 22
                "ev\\u0061l(code);",  # line 23
                "setTimeout('alert(1)', 0);",  # line 24
                "window['setInterval'](`tick(${n})`, 100);",  # line 25
                "setTimeout(prefix + '()', 0);",  # line 26
                "eval.call(null, code);",  # line 27
                "const x = {} / eval(location.hash.slice(1)) / 1;",  # line 28
                "const y = {} / (el.innerHTML = html) / 1;",  # line 29
            ]
        )
        findings = [(hit["line"], hit["rule"]) for hit in scan_js_sinks(unsafe_source)]
        self.assertEqual(
            findings,
            [
                (1, "javascript-code-execution"),
                (2, "javascript-code-execution"),
                (4, "dom-html-write"),
                (5, "dom-html-write"),
                (6, "dom-html-write"),
                (7, "dom-html-write"),
                (8, "dom-html-write"),
                (9, "dom-html-write"),
                (10, "dom-html-write"),
                (11, "dom-html-write"),
                (12, "dom-html-write"),
                (13, "dom-html-write"),
                (14, "dom-html-write"),
                (15, "javascript-code-execution"),
                (17, "javascript-code-execution"),
                (18, "javascript-code-execution"),
                (19, "javascript-code-execution"),
                (20, "javascript-code-execution"),
                (21, "javascript-code-execution"),
                (22, "javascript-code-execution"),
                (23, "javascript-code-execution"),
                (24, "javascript-code-execution"),
                (25, "javascript-code-execution"),
                (26, "javascript-code-execution"),
                (27, "javascript-code-execution"),
                (28, "javascript-code-execution"),
                (29, "dom-html-write"),
            ],
        )

    def test_detects_sinks_after_expression_ending_braces_while_preserving_statement_regexes(self) -> None:
        unsafe_divisions = "\n".join(
            [
                "const n = (() => {}) / eval(code) / 2;",  # line 1
                "const f = () => {} / eval(code) / 2;",  # line 2
                "const g = function* gen() {} / (el.innerHTML = html) / 2;",  # line 3
                "const g2 = async function* gen() {} / eval(code) / 2;",  # line 4
                "const C = class Foo extends Bar {} / eval(code) / 2;",  # line 5
                "const C2 = class Foo extends getBase(a, b) {} / eval(code) / 2;",  # line 6
                "const C3 = class Foo extends class Bar {} {} / eval(code) / 2;",  # line 7
                "export default {} / eval(code) / 2;",  # line 8
                "const m = obj.return / eval(code) / 2;",  # line 9
            ]
        )
        self.assertEqual(
            [(hit["line"], hit["rule"]) for hit in scan_js_sinks(unsafe_divisions)],
            [
                (1, "javascript-code-execution"),
                (2, "javascript-code-execution"),
                (3, "dom-html-write"),
                (4, "javascript-code-execution"),
                (5, "javascript-code-execution"),
                (6, "javascript-code-execution"),
                (7, "javascript-code-execution"),
                (8, "javascript-code-execution"),
                (9, "javascript-code-execution"),
            ],
        )

        statement_regexes = "\n".join(
            [
                "if (c) { a(); } /re-if/.test(s);",  # line 1
                "function decl() {} /re-fn/.test(s);",  # line 2
                "class Decl {} /re-cls/.test(s);",  # line 3
                "class DeclExt extends Bar {} /re-cls-ext/.test(s);",  # line 4
                "export default class {} /re-export-cls/.test(s);",  # line 5
                "export default function() {} /re-export-fn/.test(s);",  # line 6
                "const arrowAsi = () => { return 1; }",  # line 7
                "/re-arrow-asi/.test(s);",  # line 8
                "switch (x) { case 1: { a(); } /re-case/.test(s); default: { b(); } /re-default/.test(s); }",  # line 9
                "const fnWithLabel = function() { lbl: { a(); } /re-in-fn/.test(s); };",  # line 10
            ]
        )
        regexes = [(t.line, t.value) for t in tokenize_js(statement_regexes) if t.kind == "regex"]
        self.assertEqual(
            regexes,
            [
                (1, "/re-if/"),
                (2, "/re-fn/"),
                (3, "/re-cls/"),
                (4, "/re-cls-ext/"),
                (5, "/re-export-cls/"),
                (6, "/re-export-fn/"),
                (8, "/re-arrow-asi/"),
                (9, "/re-case/"),
                (9, "/re-default/"),
                (10, "/re-in-fn/"),
            ],
        )

    def test_detects_asi_separated_calls_in_arrow_bodies_without_false_positives_on_methods(self) -> None:
        arrow_eval = "const run = () => {\n  eval(code)\n  {}\n};"
        self.assertEqual(
            [(hit["line"], hit["rule"]) for hit in scan_js_sinks(arrow_eval)],
            [(2, "javascript-code-execution")],
        )

        arrow_function = "const run = () => {\n  Function(code)\n  {}\n};"
        self.assertEqual(
            [(hit["line"], hit["rule"]) for hit in scan_js_sinks(arrow_function)],
            [(2, "javascript-code-execution")],
        )

        tricky_calls = "\n".join(
            [
                "const obj = { class: () => {",  # line 1
                "  eval(code)",  # line 2
                "  {}",  # line 3
                "} };",  # line 4
                "obj.function",  # line 5
                "eval(code)",  # line 6
                "obj.function * eval(code);",  # line 7
            ]
        )
        self.assertEqual(
            [(hit["line"], hit["rule"]) for hit in scan_js_sinks(tricky_calls)],
            [
                (2, "javascript-code-execution"),
                (6, "javascript-code-execution"),
                (7, "javascript-code-execution"),
            ],
        )

        safe_methods = "\n".join(
            [
                "const obj = { eval(x) { return x; } };",
                "const ternaryObj = cond ? a : { eval(x) { return x; } };",
                "export default { Function(x) { return x; } };",
                "class C { eval(x) { return x; } }",
                "class D { x = 1\n  eval(y) { return y; }\n  static async Function(z) { return z; }\n}",
            ]
        )
        self.assertEqual(scan_js_sinks(safe_methods), [])


class JsAstModuleSpecifiersTest(unittest.TestCase):
    def test_extracts_multiline_static_reexport_and_dynamic_specifiers_ignoring_comments_strings_regexes(self) -> None:
        source = "\n".join(
            [
                "// import './commented.js';",
                "/* export * from './block-comment.js'; */",
                "import",
                "  { a, b, from as alias }",
                "  from './shared.js';",
                "import '../side-effect.js';",
                "export * as ns from './ns.js';",
                "export { c } from \"./c.js\";",
                "const fake1 = \"import './string-fake.js'\";",
                "const fake2 = /import '.\\/regex-fake.js'/g;",
                "const meta = import.meta.url;",
                "const obj = { import(x) { return x; } };",
                "obj.import('./method-call.js');",
                "async function load(name) {",
                "    const m1 = await import('./dyn.js');",
                "    const m2 = await import(`./tpl.js`);",
                "    const m3 = await import(name);",
                "    return [m1, m2, m3];",
                "}",
            ]
        )
        self.assertEqual(
            extract_module_specifiers(source),
            [
                {"kind": "import", "specifier": "./shared.js", "line": 5},
                {"kind": "import", "specifier": "../side-effect.js", "line": 6},
                {"kind": "export", "specifier": "./ns.js", "line": 7},
                {"kind": "export", "specifier": "./c.js", "line": 8},
                {"kind": "dynamic", "specifier": "./dyn.js", "line": 15},
                {"kind": "dynamic", "specifier": "./tpl.js", "line": 16},
                {"kind": "dynamic", "specifier": None, "raw": "name", "line": 17},
            ],
        )

    def test_extracts_dynamic_imports_after_class_expression_division_arrow_asi_and_computed_expressions(self) -> None:
        source = "\n".join(
            [
                "const C = class Foo extends Bar {} / import('./secret.js') / 2;",
                "const run = () => {",
                "  import('./arrow-asi.js')",
                "  {}",
                "};",
                "const scaled = 1 * import('./after-star.js');",
                "const a = import(`./${name}.js`);",
                "const b = import('./' + name);",
                "const c = import(cond ? './a.js' : './b.js');",
            ]
        )
        self.assertEqual(
            extract_module_specifiers(source),
            [
                {"kind": "dynamic", "specifier": "./secret.js", "line": 1},
                {"kind": "dynamic", "specifier": "./arrow-asi.js", "line": 3},
                {"kind": "dynamic", "specifier": "./after-star.js", "line": 6},
                {"kind": "dynamic", "specifier": None, "raw": "`./${name}.js`", "line": 7},
                {"kind": "dynamic", "specifier": None, "raw": "'./' + name", "line": 8},
                {"kind": "dynamic", "specifier": None, "raw": "cond ? './a.js' : './b.js'", "line": 9},
            ],
        )


class JsAstSurfaceAndDeclarationsTest(unittest.TestCase):
    def test_extracts_nested_static_values_with_comments_and_combined_surface(self) -> None:
        source = "\n".join(
            [
                "import { Controller } from '@hotwired/stimulus';",
                "export default class extends Controller {",
                "    static values = {",
                "        /* nested object with trailing comma */",
                "        opts: { type: Object, default: { mode: 'fast', }, },",
                "        // comment inside static values",
                "        open: Boolean,",
                "    };",
                "    static targets = ['panel', /* comment */ 'trigger'];",
                "    static outlets = ['modal'];",
                "    static classes = ['active'];",
                "    toggle(event) {",
                "        // this.dispatch('fake');",
                "        const s = \"new CustomEvent('fake')\";",
                "        this.dispatch('toggled', { detail: { open: this.openValue } });",
                "        window.dispatchEvent(new CustomEvent('uxor:toggled'));",
                "    }",
                "    #privateHelper() {}",
                "}",
            ]
        )
        ctrl = extract_controller_surface(source)
        self.assertEqual(ctrl["values"], ["{ opts: { type: Object, default: { mode: 'fast' } }, open: Boolean }"])
        self.assertEqual(ctrl["targets"], ["['panel', 'trigger']"])
        self.assertEqual(ctrl["outlets"], ["['modal']"])
        self.assertEqual(ctrl["classes"], ["['active']"])
        self.assertEqual(ctrl["actions"], ["toggle(event)"])
        self.assertEqual(ctrl["events"], ["custom:'uxor:toggled'", "dispatch:'toggled'"])

        combined = extract_js_surface(source)
        self.assertEqual(combined["values"], ctrl["values"])
        self.assertEqual(combined["actions"], ctrl["actions"])
        self.assertIn("export default class extends Controller", combined["exports"])

    def test_exported_and_declared_names_ignore_comments_strings_and_methods(self) -> None:
        lib = "\n".join(
            [
                "// export function fakeExport() {}",
                "export async function runTask() {}",
                "export const A = 1, B = 2;",
                "export class Helper { method() {} }",
            ]
        )
        self.assertEqual(extract_exported_declaration_names(lib), ["runTask", "A", "B", "Helper"])
        self.assertEqual(
            extract_module_exports_surface(lib)["exports"],
            [
                "Helper::method()",
                "export async function runTask()",
                "export class Helper",
                "export const A = 1",
                "export const B = 2",
            ],
        )

        consumer = "\n".join(
            [
                "import { runTask, A } from '../lib/shared.js';",
                "// const B = 9;",
                "const s = 'function runTask() {}';",
                "class Local { A() {} }",
                "function B() { return 1; }",
            ]
        )
        self.assertEqual(extract_declared_names(consumer), {"s": 3, "Local": 4, "B": 5})


if __name__ == "__main__":
    unittest.main()
