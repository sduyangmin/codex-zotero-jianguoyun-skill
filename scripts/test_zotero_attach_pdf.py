import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path("/home/batchcom/.codex/skills/zotero/scripts/zotero_attach_pdf.py")
SPEC = importlib.util.spec_from_file_location("zotero_attach_pdf", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ResolveTargetTests(unittest.TestCase):
    def test_auto_prefers_webdav_imported_attachment_mode(self):
        self.assertEqual(MODULE.resolve_target("auto", webdav_ready=True), "webdav_imported")

    def test_auto_without_webdav_fails_fast(self):
        with self.assertRaises(SystemExit):
            MODULE.resolve_target("auto", webdav_ready=False)


if __name__ == "__main__":
    unittest.main()
