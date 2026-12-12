"""Project representation check, not a new library requirements contract."""
import unittest

from project.native_requirements_trial import run


class NativeRequirementRepresentationTests(unittest.TestCase):
    def test_existing_generic_facilities_on_native_project_representation(self):
        run()


if __name__ == "__main__":
    unittest.main()
