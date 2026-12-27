"""The cached native library must be rebuilt when any file it is compiled from changes."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartesian_ai import native_bridge as nb  # noqa: E402


class CacheKeyTests(unittest.TestCase):
    def test_every_included_file_changes_the_key(self):
        root = nb._REPO_ROOT
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for engine in ("applicate", "spissitude", "implicate-rt"):
                for part in ("src", "include"):
                    shutil.copytree(root / "engines" / engine / part, copy / "engines" / engine / part)
            before = nb._default_cached_lib_path(copy)
            self.assertEqual(before, nb._default_cached_lib_path(root))
            for name in ("implicate-rt/src/row_thread_pool.hpp", "implicate-rt/src/implicate_rt.cpp",
                         "applicate/include/cartesian/abi.hpp"):
                path = copy / "engines" / name
                original = path.read_bytes()
                path.write_bytes(original + b"\n// changed\n")
                self.assertNotEqual(before, nb._default_cached_lib_path(copy), name)
                path.write_bytes(original)
            self.assertEqual(before, nb._default_cached_lib_path(copy))


if __name__ == "__main__":
    unittest.main()
