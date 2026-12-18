import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from tools.source_map.adapters.config.ci_yaml.extract import read_github, read_gitlab
from tools.source_map.pipeline.build import build_graph

SOURCES = {
    ".github/workflows/main.yml": b'\xef\xbb\xbfname: workflow\r\njobs:\r\n  build:\r\n    steps:\r\n    - uses: actions/checkout@v4\r\n    - run: ci/build.sh\r\n    - run: |\r\n        q: secret-sentinel\r\n        run: ci/ghost.sh\r\n    - run: ./ci/ghost.sh\r\n      working-directory: changed\r\n  test:\r\n    needs: [build, Missing]\r\n',
    ".gitlab-ci.yml": b'stages: [build, test]\nbuild:\n  script: ignored-secret\n.test:\n  script: ignored-secret\ntest:\n  needs:\n    - build\n    - job: build\n      project: remote-secret\n',
    ".github/workflows/multi.yml": b'jobs:\n  unwanted: {}\n---\njobs:\n  ghost: {}\n',
    ".github/workflows/dup.yml": b'jobs:\n  build: {}\n  "build": {}\n',
    ".github/workflows/alias.yml": b'jobs:\n  <<: *anything\n  ghost: {}\n',
    "nested/.github/workflows/ignore.yaml": b'secret-sentinel',
    ".github/workflows/nested/ignore.yml": b'secret-sentinel',
    "nested/.gitlab-ci.yml": b'secret-sentinel',
    "ci/build.sh": b'no execution',
    "ci/ghost.sh": b'no execution',
}


class CiYamlNavigationTest(unittest.TestCase):
    def test_positioned_local_refs_and_path_profiles(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            for relative, source in SOURCES.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source)
            subprocess.run(["git", "-C", tmp, "-c", "core.autocrlf=false", "add", "."], check=True)
            graph = build_graph(root, allow=tuple(SOURCES))
        nodes = {n["id"]: n for n in graph["nodes"]}
        relations = [(e["path"], e["relation"], nodes[e["source"]]["name"],
                      nodes[e["target"]]["name"], e["line"], e["byte_column"])
                     for e in graph["edges"] if e["relation"].startswith("ci_")]
        self.assertCountEqual(relations, [
            (".github/workflows/main.yml", "ci_runs_script", "build", "build.sh", 6, 12),
            (".github/workflows/main.yml", "ci_needs_job", "test", "build", 13, 13),
            (".gitlab-ci.yml", "ci_needs_job", "test", "build", 8, 7),
        ])
        jobs = [(n["path"], n["name"]) for n in graph["nodes"] if n["kind"] == "ci_job"]
        self.assertCountEqual(jobs, [(path, job) for path in (".github/workflows/main.yml", ".gitlab-ci.yml")
                                    for job in ("build", "test")])
        self.assertEqual(graph["skipped"], [
            {"path": path, "reason": "unsupported_language"} for path in
            (".github/workflows/nested/ignore.yml", "nested/.github/workflows/ignore.yaml", "nested/.gitlab-ci.yml")
        ])
        self.assertEqual([(n["path"], n.get("language")) for n in graph["nodes"]
                          if n.get("path") in ("ci/build.sh", "ci/ghost.sh")],
                         [("ci/build.sh", "bash"), ("ci/ghost.sh", "bash")])
        self.assertEqual(len(graph["diagnostics"]), 3)
        serialized = json.dumps(graph)
        for private in ("remote-secret", "secret-sentinel", "ignored-secret"):
            self.assertNotIn(private, serialized)


    def test_opaque_bounds_and_working_directory(self):
        prefix = b"jobs:\n  build:\n    steps:\n"
        positive = b"      - uses: actions/checkout@v4\n      - shell: 'bash'\n        run: './ci/build.sh'\n"
        for decoy in (b'name: [\njobs: {}\n]\n', b'name:\t"start\njobs: {}\nend"\n',
                      b'jobs:\n  "b\\u0075ild": {}\n  build: {}\n',
                      b'jobs:\n  build: {}\n  \tbad: {}\n',
                      b'jobs: &stuff\n  build: {}\n', b'jobs:\r  fake: {}\n'):
            with self.subTest(decoy=decoy):
                facts = read_github(decoy)
                self.assertEqual(facts.declarations, [])
                self.assertTrue(facts.diagnostics)
        for decoy in (b"        working-directory: elsewhere\n",
                      b"        uses: actions/example@v1\n"):
            facts = read_github(prefix + positive + decoy)
            self.assertIsNone(facts.resolver_data.references[0].target)
        cases = [
            b"defaults:\n  run:\n    working-directory: elsewhere\n" + prefix + positive,
            prefix + positive.replace(b"shell: 'bash'", b"shell: pwsh"),
            prefix + positive.replace(b"      - shell:", b"        with:\n          repository: user/other\n      - shell:"),
            prefix + positive.replace(b"      - shell:", b"        if: expression\n      - shell:"),
            prefix + positive.replace(b"      - shell:", b"        with: {path: sub}\n      - shell:"),
        ]
        for fixture in cases:
            with self.subTest(fixture=fixture):
                facts = read_github(fixture)
                self.assertIsNone(facts.resolver_data.references[0].target)
        facts = read_github(prefix + positive)
        self.assertEqual(facts.resolver_data.references[0].target, "ci/build.sh")

    def test_local_gitlab_needs_objects_are_not_cross_pipeline(self):
        source = b'''build:
  script: ignored
test:
  needs:
  - job: build
    artifacts: false
  - job: build
    parallel:
      matrix: []
  - pipeline: upstream
    job: build
'''
        facts = read_gitlab(source)
        self.assertEqual([(r.target, r.line, r.byte_column) for r in facts.resolver_data.references],
                         [("build", 5, 10), (None, 4, 3), (None, 4, 3)])

    def test_checkout_replacement_windows_and_yaml_job_types(self):
        prefix = b"jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v4\n"
        run = b"      - run: ci/build.sh\n"
        checkout = (b"      - uses: Actions/Checkout@refs/heads/feature\n"
                    b"        with:\n          repository: owner/other\n")
        self.assertIsNone(read_github(prefix + checkout + run).resolver_data.references[0].target)
        for runner in (b"    runs-on: [self-hosted, windows]\n",
                       b"    runs-on:\n      - self-hosted\n      - windows\n",
                       b"    runs-on:\n      labels: windows\n"):
            base = b"jobs:\n  build:\n" + runner + prefix.split(b"\n", 2)[2]
            self.assertIsNone(read_github(base + run).resolver_data.references[0].target)
        github = b'jobs:\n  "true": {}\n  wrong:\n    needs: [true]\n  right:\n    needs: ["true"]\n'
        self.assertEqual([r.target for r in read_github(github).resolver_data.references], [None, "true"])
        gitlab = b'build:mingw: {}\n"yes": {}\nplain:\n  needs: [yes]\nquoted:\n  needs: ["build:mingw"]\nempty:\n  needs: [ ]\n'
        self.assertEqual([r.target for r in read_gitlab(gitlab).resolver_data.references], [None, "build:mingw"])


    def test_unhandled_logical_line_breaks_cannot_hide_keys(self):
        for boundary in (b"\xc2\x85", b"\xe2\x80\xa8", b"\xe2\x80\xa9", b"\x0b", b"\r"):
            source = b"# ignored" + boundary + b"build: {}\nbuild: {}\ntest:\n  needs:\n    - build\n"
            with self.subTest(boundary=boundary):
                facts = read_gitlab(source)
                self.assertEqual(facts.declarations, [])
                self.assertEqual(len(facts.diagnostics), 1)
