import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

from semester import extract_semester  # noqa: E402

LIVE = (" x ]' ); var currentSemester = {'approvedYear':'2026','calendarAssoc':{'id':1},'code':'26271',"
        "'countInTerm':true,'endDate':{'centuryOfEra':20,'chronology':{'zone':{'ID':'UTC','fixed':true}},"
        "'dayOfMonth':24},'name':'2026-2027-1','id':132,'note':'a}b, c',"
        "'startDate':{'month':1}}; var semesterId = currentSemester.id;")
OLDER_JSON = 'var currentSemester = {"id":42,"calendarAssoc":{"id":7},"name":"2025-2026-2"};'
OLDER_PARSE = 'const currentSemester = JSON.parse(\'{\\"id\\":42,\\"name\\":\\"2025-2026-2\\"}\');'


class SemesterPage(unittest.TestCase):
    def test_live_object_literal_reads_top_level_id_not_the_nested_one(self):
        self.assertEqual(extract_semester(LIVE), {"id": 132, "name": "2026-2027-1"})

    def test_older_json_forms(self):
        self.assertEqual(extract_semester(OLDER_JSON), {"id": 42, "name": "2025-2026-2"})
        self.assertEqual(extract_semester(OLDER_PARSE), {"id": 42, "name": "2025-2026-2"})

    def test_literal_fallback_and_unknown_page(self):
        self.assertEqual(extract_semester("var semesterId = 388; var x = 1;"), {"id": 388, "name": ""})
        self.assertIsNone(extract_semester("<html><body>changed</body></html>"))


if __name__ == "__main__":
    unittest.main()
