import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.scripts.bash.extract import read_file_facts
from tools.source_map.pipeline.build import build_graph


SOURCES = {
    "ci/start.sh": br"""#!/bin/sh
# . ${0%/*}/private.sh
. ${0%/*}/env.sh
. "${0%/*}/../lib/bash.bash"
. ./cwd.sh
. "${0%/*}/untracked.sh"
cat <<'DELIM'
fake_heredoc() { :; }
. ${0%/*}/private.sh
DELIM
cat <<-NEXT
	fake_tab() { :; }
	NEXT
text='
fake_quote() { :; }
'
text=$(printf '%s' 'secret-value')
text='hi'
real_one () {
    printf '%s' "$text"
}
if true
then
    branch_fun() { :; }
fi
""",
    "lib/bash.bash": br"""#!/usr/bin/env bash
source "${BASH_SOURCE[0]%/*}/../ci/env.sh"
function real_two { :; }
echo "$(echo 'fake_nested() { :; }')"
cat <<< 'fake_here_string() { :; }'
function real_three() { :; }
""",
    "ci/env.sh": b"# env\n",
    "ci/cwd.sh": b"fake_cwd () { :; }\n",
    "ci/private.sh": b"fake_private () { :; }\n",
    "ci/broken.sh": b"#!/bin/sh\nnot_complete() {\n :\n",
}


class ShellNavigationTest(unittest.TestCase):
    def test_exact_source_and_function_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            for path, data in SOURCES.items():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (root / "ci/untracked.sh").write_bytes(b"# no file node")
            subprocess.run(["git", "-C", tmp, "-c", "core.autocrlf=false", "add", "--", *SOURCES], check=True)
            graph = build_graph(root, allow=tuple(k for k in SOURCES if k != "ci/private.sh") + ("ci/untracked.sh",))
        paths = {n["id"]: n["path"] for n in graph["nodes"]}
        links = [(e["path"], e["line"], paths[e["target"]], e["anchor"]) for e in graph["edges"]
                 if e["relation"] == "shell_source"]
        self.assertCountEqual(links, [
            ("ci/start.sh", 3, "ci/env.sh", "entry_script"),
            ("ci/start.sh", 4, "lib/bash.bash", "entry_script"),
            ("lib/bash.bash", 2, "ci/env.sh", "bash_source"),
        ])
        symbols = [(n["name"], n["line"]) for n in graph["nodes"] if n["kind"] == "shell_function"]
        self.assertCountEqual(symbols, [
            ("real_one", 19), ("branch_fun", 24), ("real_two", 3), ("real_three", 6), ("fake_cwd", 1),
        ])
        self.assertNotIn("secret-value", json.dumps(graph))
        self.assertNotIn("private.sh", json.dumps(graph))


    def test_opaque_tokens_and_open_compounds_do_not_create_functions(self):
        def names(source):
            return [name for _, name, _ in read_file_facts(source).declarations]

        valid = (
            b"printf '%s' \"$(echo 'fake_sub() { :; }')\"\n"
            b"printf '%s' <(echo 'fake_process() { :; }')\n"
            b"x=$'a\\'b\\\"'\n"
            b"printf ok#inline-not-comment # foo() { :; }\n"
            b"real() { :; }\n"
        )
        self.assertEqual(names(valid), ["real"])
        unchecked = [
            b"arr=(\nfake() { :; }\n)\n",
            b"case in\nchoice) fake() { :; };;\nesac\n",
            b"[[ regex =~ ^case ]]\nfake() { :; }\n",
            b"if true\nthen\n fake() { :; }\n",
            b"else fake() { :; }\n",
            b"empty() { ; }\n",
            b"echo \"$(cat <<EOF\nfake() { :; }\nEOF\n)\"\n",
            b"cat <<EOF\ncontinuation\\\nEOF\nfake() { :; }\n",
            b"cat <<-EOF\n  EOF\nfake() { :; }\n",
            b"cat <<'EOF\nfake() { :; }\n",
        ]
        for source in unchecked:
            with self.subTest(source=source):
                self.assertEqual(names(source), [])
        queued = b"cat <<ONE <<-'TWO'\nfake() { :; }\nONE\n\tnoise\n\tTWO\nreal() { :; }"
        self.assertEqual(names(queued), ["real"])
        escaped = b"fo\\\no() { :; }\n"
        self.assertEqual(names(escaped), [])

    def test_static_source_prefix_bom_and_shell_mode(self):
        data = (b"\xef\xbb\xbf#!/usr/bin/env bash\r\n"
                b"# Vi\xe1\xbb\x87t\r\n"
                b'. "${BASH_SOURCE[0]%/*}/env.sh"\r\n'
                b'. "${0%/*}/../top.sh"\r\n')
        facts = read_file_facts(data)
        self.assertEqual([(r.target, r.anchor, r.line, r.byte_column) for r in facts.resolver_data],
                         [("env.sh", "bash_source", 3, 25), ("../top.sh", "entry_script", 4, 12)])
        for source in (
            b'echo hi\n. "${0%/*}/env.sh"\n',
            b'. "${0%/*}/env.sh" && foo\n',
            b'. "${0%/*}/env.sh" extra\n',
            b'#!/usr/bin/env sh\nsource "${0%/*}/env.sh"\n',
        ):
            with self.subTest(source=source):
                self.assertEqual(read_file_facts(source).resolver_data, [])
        for target in (b"$DIR/file.sh", b"./cwd.sh", b"/abs.sh", b"'${0%/*}/single.sh'",
                       b'"${0%/*}/glob*.sh"', b'"${0%/*}/wrong.py"'):
            facts = read_file_facts(b". " + target + b"\n")
            self.assertEqual([r.target for r in facts.resolver_data], [None])


    def test_reserved_functions_compound_phase_and_logical_heredoc_rows(self):
        for source in (
            b"if() { :; }\n", b"for() { :; }\n", b"then() { :; }\n", b"function else { :; }\n",
            b"coproc Worker {\n nested() { :; }\n}\n",
            b"time {\n nested() { :; }\n}\n", b"! {\n nested() { :; }\n}\n",
            b"! (\n nested() { :; }\n)\n", b"! if true; then nested() { :; }; fi\n",
            b"! nested() { :; }\n",
            b"if true;\n missing_then() { :; }\nfi\n",
            b"while true;\n missing_do() { :; }\ndone\n",
        ):
            with self.subTest(source=source):
                self.assertEqual(read_file_facts(source).declarations, [])
        # An interior tab after joining is not leading whitespace on the logical line.
        source = b"cat <<-EOF\nEO\\\n\tF\nfake() { :; }\nEOF\nreal() { :; }\n"
        self.assertEqual([name for _, name, _ in read_file_facts(source).declarations], ["real"])
        combined = b"cat <<-EOF\n\tEO\\\nF\nreal() { :; }\n"
        self.assertEqual([name for _, name, _ in read_file_facts(combined).declarations], ["real"])

    def test_negated_simple_test_inside_a_complete_function(self):
        script = b"""is_usable() {
    if ! command -v git >/dev/null; then
        return 1
    fi
    if ! info="$(printf '%s' yes)"; then
        return 1
    fi
    if ! [ -d . ]; then
        return 1
    fi
}
real_after() { :; }
"""
        facts = read_file_facts(script)
        self.assertEqual(facts.diagnostics, [])
        self.assertEqual([name for _, name, _ in facts.declarations], ["is_usable", "real_after"])
