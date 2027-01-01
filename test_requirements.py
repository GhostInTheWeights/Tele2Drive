import tempfile
import unittest
from unittest import mock

import requirements


class RequirementsTest(unittest.TestCase):
    def test_missing_files_are_reported_with_links(self):
        with tempfile.TemporaryDirectory() as empty:
            found = "\n".join(requirements.missing(empty, system32=empty))
        self.assertIn(requirements.VC_LINK, found)
        self.assertIn("tdjson.dll", found)
        self.assertIn(requirements.REPO_LINK, found)

    def test_installs_only_after_a_yes(self):
        runs = []

        def run(command):
            runs.append(command)
            return mock.Mock(returncode=0)

        problems = [requirements.VC_LINK]
        with mock.patch("shutil.which", return_value="winget"):
            self.assertFalse(requirements.offer_vc_install(problems, lambda _: "", run))
            self.assertEqual(runs, [])
            self.assertTrue(requirements.offer_vc_install(problems, lambda _: "y", run))
        self.assertIn("Microsoft.VCRedist.2015+.x64", runs[0])

    def test_this_project_has_its_dlls(self):
        self.assertNotIn("TDLib files", "\n".join(requirements.missing("tdlib")))


if __name__ == "__main__":
    unittest.main()
