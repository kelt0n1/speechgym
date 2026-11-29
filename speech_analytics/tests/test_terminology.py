import unittest
import app
from defense import DefenseWorkflow
from test_defense_pipeline import Provider, outputs, TEXT

class TerminologyTests(unittest.TestCase):
    def run_report(self, replies, notes=""):
        return DefenseWorkflow(Provider(replies)).run(app.ReportRequest(whisper_json={"text":TEXT},notes=notes))

    def test_reference_definition_is_preserved_exactly(self):
        replies=outputs()
        reference="Классификация — отнесение объектов к заранее заданным категориям. Источник: заметки курса."
        term=replies[0]["terminology"][0]
        term.update(issue="consistent",referenceQuote=reference,definition="Парафраз модели")
        item=self.run_report(replies,reference)["report"]["terminology"]["items"][0]
        self.assertEqual(item["status"],"correct")
        self.assertEqual(item["definition"],"Парафраз модели")
        self.assertEqual(item["referenceQuote"],reference)

    def test_without_reference_contextual_analysis_stays_useful_and_uncertain(self):
        item=self.run_report(outputs())["report"]["terminology"]["items"][0]
        self.assertEqual(item["status"],"needs_review")
        self.assertTrue(item["explanation"])
        self.assertTrue(item["suggestion"])
        self.assertEqual(item["source"],"")

    def test_missing_model_definition_is_not_replaced_by_application_text(self):
        reference='Классификация: отнесение объектов к заданным категориям. Источник: учебный словарь.'
        provider=Provider(outputs())
        result=DefenseWorkflow(provider).run(app.ReportRequest(whisper_json={'text':TEXT},notes=reference))
        self.assertEqual(len(provider.calls),3)
        self.assertEqual(result['report']['terminology']['items'][0]['referenceQuote'],'')

    def test_asr_spelling_does_not_discard_a_supplied_scientific_definition(self):
        reference='Макроусреднённая F1-мера: невзвешенное среднее F1 по классам. Источник: учебный словарь.'
        spoken='Макроусредненная f1 мера используется для сравнения.'
        replies=outputs()
        replies[0]['terminology'][0].update(term='макроусредненная f1 мера',
            quote={'segmentId':'S1','quote':spoken},referenceQuote=reference,issue='consistent')
        result=DefenseWorkflow(Provider(replies)).run(app.ReportRequest(whisper_json={'text':TEXT+' '+spoken},notes=reference))
        term=result['report']['terminology']['items'][0]
        self.assertEqual(term['status'],'correct')
        self.assertEqual(term['referenceQuote'],reference)

    def test_model_reference_does_not_block_delivery(self):
        replies=outputs()
        reference='Определение, предложенное DeepSeek.'
        replies[0]['terminology'][0]['referenceQuote']=reference
        provider=Provider(replies)
        result=DefenseWorkflow(provider).run(app.ReportRequest(whisper_json={'text':TEXT}))
        self.assertEqual(len(provider.calls),3)
        self.assertEqual(result['report']['terminology']['items'][0]['referenceQuote'],reference)
