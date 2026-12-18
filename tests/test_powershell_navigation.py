import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.scripts.powershell.extract import read_file_facts
from tools.source_map.pipeline.build import build_graph

SOURCES = {
    "tools/entry.ps1": b"\xef\xbb\xbf" + br"""# . $PSScriptRoot/private.ps1
param([int]$Value)
Write-Output ready
. "$PSScriptRoot\..\mod\Core.ps1"
. ${psscriptroot}/../mod/More.ps1
. ./cwd.ps1
. '$PSScriptRoot/private.ps1'
& "$PSScriptRoot/private.ps1"
. "$PSScriptRoot/private.ps1" -Extra
. "$PSScriptRoot/../../outside.ps1"
. "$PSScriptRoot/untracked.ps1"
if ($Value) {
    . "$PSScriptRoot/private.ps1"
    function Hidden { 0 }
}
$literal = @'
function HiddenHere { 0 }
. "$PSScriptRoot/private.ps1"
PS_CLOSE
<#
function HiddenComment { 0 }
#>
$expand = "$( 'function HiddenExpansion { 0 }' )"
function script:Show-Report($Name) {
    Write-Output $Name
}
native --% function HiddenNative { 0 }
function Fortify { }
""".replace(b"PS_CLOSE", b"'@").replace(b"\n", b"\r\n"),
    "mod/Core.ps1": b"function Start-Core { }\n",
    "mod/More.ps1": b"function global:More { }\n",
    "tools/cwd.ps1": b"",
    "tools/private.ps1": b"should not open",
    "tools/broken.ps1": b"function Unclosed {\n",
    "tools/NoConfig.psd1": b"@{Secret='do-not-read'}",
}


class PowershellNavigationTest(unittest.TestCase):
    def test_top_level_exact_sources_and_complete_scoped_functions(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            for path, data in SOURCES.items():
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (root / "tools/untracked.ps1").write_text("untracked")
            subprocess.run(["git", "-C", tmp, "-c", "core.autocrlf=false", "add", "--", *SOURCES], check=True)
            graph = build_graph(root, allow=tuple(k for k in SOURCES if k != "tools/private.ps1") +
                                             ("tools/untracked.ps1",))
        paths = {n["id"]: n["path"] for n in graph["nodes"]}
        links = [(e["path"], e["line"], e["byte_column"], paths[e["target"]]) for e in graph["edges"]
                 if e["relation"] == "powershell_dot_source"]
        self.assertCountEqual(links, [
            ("tools/entry.ps1", 4, 18, "mod/Core.ps1"),
            ("tools/entry.ps1", 5, 19, "mod/More.ps1"),
        ])
        symbols = [(n["name"], n["line"], n["byte_column"], n.get("scope"))
                   for n in graph["nodes"] if n["kind"] == "powershell_function"]
        self.assertCountEqual(symbols, [
            ("Start-Core", 1, 10, None), ("More", 1, 17, "global"),
            ("Show-Report", 24, 17, "script"), ("Fortify", 28, 10, None),
        ])
        self.assertNotIn("private.ps1", json.dumps(graph))
        self.assertNotIn("do-not-read", json.dumps(graph))


    def test_opaque_payloads_and_complete_standalone_command(self):
        fixtures = [
            b'$String = "$(\n \'function Ghost { }\'\n)"\n',
            b'$String = @"\nfunction Ghost { }\n. "$PSScriptRoot/ghost.ps1"\nHERE_END\n',
            b'$String = \'text\'\'quoted\nfunction Ghost { }\n\'\n',
            b'Write-Output \x60\nfunction Ghost { }\n',
            b'exe --% ; function Ghost { }; . $PSScriptRoot/ghost.ps1\n',
            b'Get-Content foo |\n. $PSScriptRoot/ghost.ps1\n',
            b'Get-Content foo &&\n. $PSScriptRoot/ghost.ps1\n',
            b'. \x60\n$PSScriptRoot/ghost.ps1\n',
            b'$x=$(function Ghost { }; . $PSScriptRoot/ghost.ps1)\n',
        ]
        for fixture in fixtures:
            fixture = fixture.replace(b"HERE_END", b'"@')
            with self.subTest(fixture=fixture):
                facts = read_file_facts(fixture + b"function Real { }\n")
                self.assertEqual([name for _, name, _ in facts.declarations], ["Real"])
                self.assertEqual(facts.resolver_data, [])
        for broken in (b'. $PSScriptRoot/ghost.ps1 (', b'. $PSScriptRoot/ghost.ps1 {',
                       b'function Ghost { } invalid\n', b'Write-Output \xe2\x80\x9c\nfunction Ghost { }\n'):
            facts = read_file_facts(broken)
            self.assertEqual(facts.declarations, [])
            self.assertEqual(facts.resolver_data, [])

    def test_root_assignment_nonliteral_paths_and_exact_offsets(self):
        source = (b"\xef\xbb\xbf<# Vi\xe1\xbb\x87t #>. $PSScriptRoot/known.ps1;\r\n"
                  b"$psscriptroot = 'rewritten-path'\r\n"
                  b". $PSScriptRoot/unknown.ps1\r\n")
        facts = read_file_facts(source)
        self.assertEqual([(r.target, r.reason, r.line) for r in facts.resolver_data],
                         [("known.ps1", None, 1), (None, "script_root_assignment", 3)])
        self.assertEqual(facts.resolver_data[0].byte_column, source.index(b"known.ps1") + 1)
        for arg in (b'$PSScriptRootSuffix/a.ps1', b"'$PSScriptRoot/a.ps1'",
                    b'"$PSScriptRoot/$(Get-Target).ps1"', b'"$PSScriptRoot\\\\remote.ps1"',
                    b'$PSScriptRoot/a.ps1:stream', b'$PSScriptRoot/a.ps1?query', b'./cwd.ps1'):
            facts = read_file_facts(b". " + arg + b"\n")
            self.assertEqual([r.target for r in facts.resolver_data], [None])


    def test_logical_pipeline_control_and_destructuring_guards(self):
        for source in (
            b'. "$PSScriptRoot/ghost.ps1"\n| Write-Output\n',
            b'. "$PSScriptRoot/ghost.ps1"\n<# trivia #>\n| Write-Output\n',
            b'. "$PSScriptRoot/ghost.ps1"\n&& Write-Output\n',
            b'if ($true)\n. $PSScriptRoot/ghost.ps1\n',
            b'foreach ($x in $y)\nfunction Ghost { }\n',
            b'if ($foo) { } elseif ($bar)\n. $PSScriptRoot/ghost.ps1\n',
        ):
            with self.subTest(source=source):
                facts = read_file_facts(source)
                self.assertEqual(facts.declarations, [])
                self.assertEqual(facts.resolver_data, [])
        for assignment in (b"$PSScriptRoot, $other = 'x','y'",
                           b"$other, $PSScriptRoot='x','y'",
                           b"$one, $two, ${script:PSScriptRoot} = 'x','y','z'"):
            facts = read_file_facts(assignment + b"\n. $PSScriptRoot/ghost.ps1\n")
            self.assertEqual([r.reason for r in facts.resolver_data], ["script_root_assignment"])
        actual = read_file_facts(b'. "$PSScriptRoot/real.ps1";\nWrite-Output okay\n')
        self.assertEqual([r.target for r in actual.resolver_data], ["real.ps1"])
