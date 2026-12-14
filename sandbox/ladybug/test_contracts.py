import unittest
from sandbox.ladybug.contracts import material_selection

class MaterialSelectionTests(unittest.TestCase):
    def test_members_are_strings(self) -> None:
        result = material_selection({"query":"q","query_revision":1,"binding_revision":2,"members":["a","b"]})
        self.assertEqual(set(result["members"]), {"a","b"})

    def test_other_shapes_rejected(self) -> None:
        for members in ([{"id":"a"}], [[{"id":"a"}]], "a", None):
            with self.subTest(members=members), self.assertRaisesRegex(TypeError, "material selection"):
                material_selection({"query":"q","query_revision":1,"binding_revision":2,"members":members})

if __name__ == "__main__":
    unittest.main()
