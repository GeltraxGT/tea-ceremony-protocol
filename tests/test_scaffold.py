import unittest


class ScaffoldTest(unittest.TestCase):
    def test_contract_present(self):
        with open("CONTRACT.md", encoding="utf-8") as fh:
            self.assertIn("Tea Ceremony Protocol", fh.read())


if __name__ == "__main__":
    unittest.main()
