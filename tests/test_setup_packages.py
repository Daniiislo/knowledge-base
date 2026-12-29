"""Tests for the independent runtime package verifier; no network or tool execution."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from plugins.kb.runtime.packages import Package, PackageError, install_package, installed_package


def assert_inherited_windows_acl(case, folder):
    """Restricted-token host access depends on retaining inherited sandbox SIDs."""
    import ctypes
    import ctypes.wintypes as wt

    descriptor = ctypes.c_void_p()
    security = ctypes.windll.advapi32
    case.assertEqual(security.GetNamedSecurityInfoW(
        str(folder), 1, 4, None, None, None, None, ctypes.byref(descriptor)), 0)
    try:
        control, revision = wt.WORD(), wt.DWORD()
        case.assertNotEqual(security.GetSecurityDescriptorControl(
            descriptor, ctypes.byref(control), ctypes.byref(revision)), 0)
        case.assertEqual(control.value & 0x1000, 0)
    finally:
        ctypes.windll.kernel32.LocalFree(descriptor)


def archive_for(items):
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in items:
            archive.writestr(name, data)
    return output.getvalue()


def descriptor(data, values=None):
    values = {"runtime/tool.dat": b"verified fixture"} if values is None else values
    return Package("tool", "1.2.3", "assets/tool.zip", sha256(data).hexdigest(), len(data),
                   {path: sha256(value).hexdigest() for path, value in values.items()})


@unittest.skipUnless(os.name == "nt", "preview installer publishes only on Windows")
class SetupPackagesTest(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.catalog = self.root / "plugin"
        self.assets = self.catalog / "assets"
        self.assets.mkdir(parents=True)
        self.cache = self.root / "cache"
        self.values = {"runtime/tool.dat": b"verified fixture"}
        self.original = archive_for(self.values.items())
        self.package = descriptor(self.original)
        self.write(self.original)

    def write(self, data):
        (self.assets / "tool.zip").write_bytes(data)

    def test_cold_cache_and_staging_preserve_inherited_windows_acl(self):
        from plugins.kb.runtime import packages

        original = packages._stage_archive

        def check_stage(catalog, package, archive):
            assert_inherited_windows_acl(self, archive.parent)
            return original(catalog, package, archive)

        with patch.object(packages, "_stage_archive", side_effect=check_stage):
            result = install_package(self.cache, self.catalog, self.package)
        for folder in (self.cache, result.parent, result):
            assert_inherited_windows_acl(self, folder)

    def test_exact_install_offline_and_cache_tampering(self):
        self.assertIsNone(installed_package(self.cache, self.package))
        self.assertFalse(self.cache.exists())
        result = install_package(self.cache, self.catalog, self.package)
        self.assertEqual(result, self.cache / "tool" / f"1.2.3-{self.package.sha256}")
        self.assertEqual((result / "runtime" / "tool.dat").read_bytes(), self.values["runtime/tool.dat"])
        (self.assets / "tool.zip").unlink()
        self.assertEqual(installed_package(self.cache, self.package), result)
        self.assertEqual(install_package(self.cache, self.catalog, self.package), result)
        (result / "runtime" / "tool.dat").write_bytes(b"tampered")
        self.assertIsNone(installed_package(self.cache, self.package))
        with self.assertRaises(PackageError):
            install_package(self.cache, self.catalog, self.package)
        self.assertEqual((result / "runtime" / "tool.dat").read_bytes(), b"tampered")

    def test_wrong_hash_size_or_manifest_and_unlisted_members_never_publish(self):
        cases = [
            (self.original, replace(self.package, sha256="0" * 64)),
            (self.original, replace(self.package, size=self.package.size - 1)),
            (self.original, replace(self.package, files={"runtime/tool.dat": "0" * 64})),
            (extra := archive_for([*self.values.items(), ("unexpected.dat", b"deny")]), descriptor(extra)),
            (extra_dir := archive_for([*self.values.items(), ("unexpected/", b"")]), descriptor(extra_dir)),
            (alias := archive_for([*self.values.items(), ("RUNTIME/TOOL.DAT", b"deny")]), descriptor(alias)),
            (dup_prefix := archive_for([*self.values.items(), ("RUNTIME/other.dat", b"deny")]),
             descriptor(dup_prefix, self.values | {"RUNTIME/other.dat": b"deny"})),
            (travel := archive_for([*self.values.items(), ("../outside.dat", b"deny")]), descriptor(travel)),
            (missing := archive_for([]), descriptor(missing)),
        ]
        for data, package in cases:
            with self.subTest(package=package):
                self.write(data)
                with self.assertRaises(PackageError):
                    install_package(self.cache, self.catalog, package)
                self.assertIsNone(installed_package(self.cache, package))
        self.assertFalse((self.root / "outside.dat").exists())
        self.assertFalse(any(self.cache.glob("tool/*")))

    def test_windows_names_and_symlink_members_are_refused(self):
        for path in ("CON.txt", "aux", "runtime/file.", "runtime/ABCDEF~1.DLL", "runtime/name:stream",
                     "runtime\\file", "A//B.dat", "/outside.dat", "runtime/../file", "C:/file"):
            data = archive_for([(path, b"deny")])
            self.write(data)
            package = descriptor(data, {path: b"deny"})
            with self.subTest(path=path), self.assertRaises(PackageError):
                install_package(self.cache, self.catalog, package)
        symlink = ZipInfo("runtime/tool.dat")
        symlink.create_system = 3
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        data = archive_for([(symlink, b"outside.dat")])
        self.write(data)
        with self.assertRaises(PackageError):
            install_package(self.cache, self.catalog, descriptor(data, {"runtime/tool.dat": b"outside.dat"}))

    def test_existing_directory_and_hardlink_cache_are_never_overwritten(self):
        existing = self.cache / "tool" / f"1.2.3-{self.package.sha256}"
        existing.mkdir(parents=True)
        with self.assertRaises(PackageError):
            install_package(self.cache, self.catalog, self.package)
        self.assertEqual(list(existing.iterdir()), [])
        outside = self.root / "outside.dat"
        outside.write_bytes(self.values["runtime/tool.dat"])
        (existing / "runtime").mkdir()
        os.link(outside, existing / "runtime" / "tool.dat")
        self.assertIsNone(installed_package(self.cache, self.package))
        with self.assertRaises(PackageError):
            install_package(self.cache, self.catalog, self.package)

    def test_expanded_data_cap_prevents_publish(self):
        with patch("plugins.kb.runtime.packages._MAX_EXPANDED_BYTES", 8):
            with self.assertRaises(PackageError):
                install_package(self.cache, self.catalog, self.package)
        self.assertIsNone(installed_package(self.cache, self.package))


    def test_signed_catalog_size_still_does_not_allow_bad_zip_directory_counts(self):
        wrong_count = self.original[:-14] + b"\x02\x00\x02\x00" + self.original[-10:]
        fake_zip64 = self.original[:-42] + b"PK\x06\x07" + self.original[-38:]
        for data in (wrong_count, fake_zip64, self.original + b"trailing package data", self.original[:18]):
            self.write(data)
            with self.assertRaises(PackageError):
                install_package(self.cache, self.catalog, descriptor(data))

    def test_winning_concurrent_bad_destination_is_preserved(self):
        real_rename = os.rename
        final = self.cache / "tool" / f"1.2.3-{self.package.sha256}"

        def race(source, target):
            target.mkdir()
            (target / "keep.txt").write_bytes(b"other creator")
            return real_rename(source, target)

        with patch("plugins.kb.runtime.packages.os.rename", side_effect=race), self.assertRaises(PackageError):
            install_package(self.cache, self.catalog, self.package)
        self.assertEqual((final / "keep.txt").read_bytes(), b"other creator")
        self.assertEqual(list(final.parent.iterdir()), [final])


    def test_approved_https_bytes_still_need_pin_and_cache_without_network(self):
        from urllib.error import URLError

        url = "https://github.com/Daniiislo/knowledge-base/releases/download/v0.1.0/tool.zip"
        package = replace(self.package, source=url)
        with patch("plugins.kb.runtime.packages._open_release", return_value=BytesIO(self.original)) as transport:
            final = install_package(self.cache, self.catalog, package)
            self.assertEqual(install_package(self.cache, self.catalog, package), final)
            transport.assert_called_once_with(url)
        unrelated_cache = self.root / "malformed-cache"
        with patch("plugins.kb.runtime.packages._open_release", return_value=BytesIO(b"bad")):
            with self.assertRaises(PackageError):
                install_package(unrelated_cache, self.catalog, package)
        with patch("plugins.kb.runtime.packages._open_release",
                   side_effect=URLError("https://approved.invalid/signed?token=sensitive")):
            with self.assertRaisesRegex(PackageError, "^cannot retrieve approved package$"):
                install_package(unrelated_cache, self.catalog, package)
        self.assertIsNone(installed_package(unrelated_cache, package))


class VueSelectionTest(unittest.TestCase):
    def test_compiler_is_found_where_the_assembled_plugin_keeps_it(self):
        from plugins.kb.runtime.requirements import select_runtimes
        from tools.source_map.adapters.catalog import PROFILES

        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            plugin = root / "plugin"

            def select(major):
                return select_runtimes(["src/App.vue"], plugin, root / "repo", root / "cache", {}, PROFILES, root, major)

            with self.assertRaisesRegex(ValueError, "Install the separate"):
                select("3")
            entry = plugin / "engine/vue-3/node_modules/@vue/compiler-sfc/dist/compiler-sfc.cjs.js"
            entry.parent.mkdir(parents=True)
            entry.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Select the project's Vue major"):
                select(None)


class SetupPackageOriginsTest(unittest.TestCase):
    def test_initial_and_redirect_origins_are_strict(self):
        from plugins.kb.runtime.packages import _release_url

        valid = "https://github.com/Daniiislo/knowledge-base/releases/download/v0.1.0/tool.zip"
        self.assertTrue(_release_url(valid, redirect=False))
        for url in (valid + "?token=bad", valid + "#x", valid.replace("github.com/", "github.com:443/"),
                    valid.replace("https://", "http://"), valid.replace("github.com", "github.com.bad.invalid"),
                    valid.replace("Daniiislo", "other"), valid.replace("/tool.zip", "/../tool.zip"),
                    valid.replace("github.com", "name@github.com")):
            self.assertFalse(_release_url(url, redirect=False), url)
        self.assertTrue(_release_url("https://release-assets.githubusercontent.com/github-production-release-asset/abc?sig=opaque",
                                     redirect=True))
        self.assertTrue(_release_url("https://objects.githubusercontent.com/github-production-release-asset/abc?sig=opaque",
                                     redirect=True))
        for url in ("http://release-assets.githubusercontent.com/a", "https://objects.githubusercontent.com:443/a",
                    "https://username@objects.githubusercontent.com/a", "https://evil.invalid/a"):
            self.assertFalse(_release_url(url, redirect=True), url)
