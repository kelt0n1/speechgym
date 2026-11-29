import unittest
from report_content import model_sections, blocks


class ModelContentTests(unittest.TestCase):
    def rendered(self, data):
        return '\n'.join(text for _, _, value in model_sections(data) for _, body in blocks(value) for text in body)

    def test_historical_summary_keeps_real_text_without_empty_tabs(self):
        data = {'strengths': ['Сохранённый вывод модели.'], 'blockers': ['Конкретная правка модели.'],
                'nextVersion': {'title':'', 'blocks':[], 'fullText':''},
                'terminology': {'available':False, 'items':[]},
                'statusSummary': 'Универсальная фраза приложения, которой быть не должно.'}
        sections = model_sections(data)
        self.assertEqual([key for key, _, _ in sections], ['passport'])
        self.assertIn('Сохранённый вывод модели.', self.rendered(data))
        self.assertIn('Конкретная правка модели.', self.rendered(data))
        self.assertNotIn('Универсальная фраза', self.rendered(data))

    def test_all_model_fields_and_plain_text_survive(self):
        text = 'Свободный ответ DeepSeek.\nВторой абзац без подстановок.'
        data = {'modelOutput': {'diagnosis': {'customObservation':'Особый вывод.', 'limitations':['Оговорка самой модели.']},
                                'coaching': {'unstructuredText':text, 'extraAdvice':'Дополнительная мысль модели.'}, 'rewrite': {}}}
        self.assertEqual([key for key, _, _ in model_sections(data)], ['passport','preparation'])
        rendered = self.rendered(data)
        self.assertIn(text, rendered)
        self.assertIn('Особый вывод.', rendered)
        self.assertIn('Оговорка самой модели.', rendered)
        self.assertIn('Дополнительная мысль модели.', rendered)

    def test_application_defaults_are_not_added_to_model_text(self):
        data = {'defenseAnalysis': {'schemaVersion':'defense-v2.0', 'executiveSummary':'Только ответ модели.',
                'limitations':['Служебная универсальная оговорка.'], 'provenance':{'provider':'DeepSeek'}}}
        self.assertEqual(self.rendered(data), 'Только ответ модели.')

    def test_no_four_item_truncation(self):
        statements = [f'Вывод номер {i}.' for i in range(12)]
        rendered = self.rendered({'strengths':statements})
        for statement in statements:
            self.assertIn(statement, rendered)
