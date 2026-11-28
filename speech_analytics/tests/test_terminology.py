import unittest

import app


class TerminologyTests(unittest.TestCase):
    def setUp(self):
        self.pitch = {
            "transcript": "Корреляция доказывает причинную связь.",
            "user_notes": "Корреляция — статистическая связь между переменными. Источник: учебник курса.",
        }
        self.item = {
            "term": "Корреляция", "quote": self.pitch["transcript"], "status": "incorrect",
            "definition": "Выдуманное определение модели",
            "reference_quote": "Корреляция — статистическая связь между переменными.",
            "explanation": "Связь не доказывает причинность.",
            "suggestion": "Не делайте вывод о причине только по корреляции.",
        }

    def check_item(self, item=None, pitch=None):
        return app.validate_terminology({"items": [item or self.item]}, pitch or self.pitch)

    def test_grounded_definition_is_preserved_exactly(self):
        result = self.check_item()
        self.assertTrue(result["available"])
        item = result["items"][0]
        self.assertEqual(item["status"], "incorrect")
        self.assertEqual(item["definition"], self.item["reference_quote"])
        self.assertEqual(item["referenceQuote"], self.item["reference_quote"])
        self.assertNotIn("Выдуманное", item["definition"])

    def test_without_reference_no_definitive_verdict_or_definition_is_shown(self):
        for verdict in ("correct", "incorrect"):
            with self.subTest(verdict=verdict):
                result = self.check_item({**self.item, "status": verdict}, {**self.pitch, "user_notes": ""})
                item = result["items"][0]
                self.assertEqual(item["status"], "needs_review")
                self.assertEqual(item["definition"], "")
                self.assertEqual(item["referenceQuote"], "")
                self.assertNotIn(self.item["explanation"], item["explanation"])

    def test_invented_audio_quote_or_unmentioned_term_is_discarded(self):
        self.assertEqual(self.check_item({**self.item, "quote": "Этого не было в речи"})["items"], [])
        self.assertEqual(self.check_item({**self.item, "term": "Дисперсия"})["items"], [])

    def test_invented_reference_cannot_confirm_a_verdict(self):
        result = self.check_item({**self.item, "reference_quote": "Корреляция — причинная связь."})
        self.assertEqual(result["items"][0]["status"], "needs_review")

    def test_legacy_and_empty_reports_are_distinguished(self):
        self.assertFalse(app.validate_terminology(None, self.pitch)["available"])
        self.assertTrue(app.validate_terminology({"items": []}, self.pitch)["available"])

    def test_tag_parser_reads_new_section_without_changing_passport(self):
        parsed = app.parse_tagged_model_response(
            "<passport_pitch><strengths><item>Метод описан</item></strengths>"
            "<terminology><items><item><term>Корреляция</term>"
            "<quote>Корреляция доказывает причинную связь.</quote><status>incorrect</status>"
            "<reference_quote>Корреляция — статистическая связь между переменными.</reference_quote>"
            "</item></items></terminology></passport_pitch>", "passport_pitch"
        )
        self.assertEqual(parsed["passport_pitch"]["strengths"], ["Метод описан"])
        result = app.validate_terminology(parsed["terminology"], self.pitch)
        self.assertEqual(result["items"][0]["status"], "incorrect")


if __name__ == "__main__":
    unittest.main()
