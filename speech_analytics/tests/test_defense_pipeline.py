import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import app
from defense import DefenseWorkflow, CRITERIA, observations


TEXT = 'Цель исследования — сравнить методы классификации обращений. Обучающая выборка содержит 200 обращений. Результат второго метода выше, но проверка статистической значимости не проводилась. Личный вклад — подготовка данных и анализ ошибок классификации.'
EVIDENCE = {'segmentId': 'S1', 'quote': 'Цель исследования — сравнить методы классификации обращений.'}
ACTION = {'priority': 'high', 'title': 'Связать результат и метод', 'evidence': [EVIDENCE],
          'problem': 'Результат сравнения в записи приведён без объяснения критериев проверки.',
          'whyItMatters': 'Комиссии нужно понять основание сравнения методов.',
          'action': 'Объясните критерий сравнения и его ограничения в одном отдельном предложении.',
          'successCriterion': 'Слушатель может назвать критерий сравнения и его ограничение.'}


def outputs():
    diagnosis = {
        'executiveSummary': 'Комиссия услышит цель исследования классификации обращений и увидит попытку сравнения методов. '
            'Однако из записи недостаточно понятно, по какому критерию выбран второй метод и какие ошибки он допускает. '
            'Сначала нужно объяснить способ сравнения, затем отдельно обозначить личный вклад и ограничения результата.',
        'researchStory': 'Проблема связана с классификацией обращений. Цель названа явно. Методы упомянуты, однако критерий выбора лучшего метода в записи не раскрыт.',
        'readinessSummary': 'Это короткий фрагмент защиты: для полноценной репетиции нужно раскрыть метод проверки и результаты.',
        'strengths': ['Цель сформулирована ясно.'],
        'criteria': [{'id': key, 'score': 2, 'reasoning': 'Цель сравнения обозначена, но основания выбора метода требуют пояснения.',
                      'evidence': [EVIDENCE], 'nextStep': 'Свяжите цель исследования с конкретным способом оценки.'} for key in CRITERIA],
        'structure': [{'title': name, 'status': 'unclear', 'evidence': [EVIDENCE],
                       'diagnosis': 'Связь данного раздела с результатом нужно уточнить в следующем прогоне.',
                       'improvement': 'Добавьте переход от задачи к способу проверки результата.'}
                      for name in ('Цель', 'Методы', 'Результаты', 'Вклад', 'Ограничения')],
        'priorityActions': [copy.deepcopy(ACTION) for _ in range(3)],
        'terminology': [{'term': 'Классификация', 'quote': EVIDENCE, 'issue': 'undefined',
                         'explanation': 'Не объяснено, какие категории должны присваиваться обращениям.',
                         'definition': 'Отнесение объектов к заранее заданным категориям.', 'referenceQuote': '',
                         'suggestion': 'Назовите категории обращений и приведите один пример.'}],
        'terminologySummary': 'В записи есть термины, для которых требуется краткое контекстное пояснение.',
        'deliveryAdvice': [copy.deepcopy(ACTION) for _ in range(2)], 'missingInformation': ['Не названа метрика сравнения.'],
    }
    coaching = {
        'questions': [{'question': 'Почему выбран именно этот критерий сравнения методов?',
                       'whyAsked': 'Комиссия проверяет обоснованность выбора способа оценки.',
                       'answerStrategy': 'Назовите критерий, объясните его связь с задачей и честно обозначьте, какие свойства решения он не измеряет.',
                       'needsPreparation': 'Подготовьте обоснование выбора критерия.'} for _ in range(5)],
        'rehearsalPlan': [{'title': 'Проверка ясности результата', 'minutes': 3,
                          'instruction': 'Объясните результат сравнения коллеге и попросите повторить основание выбора метода.',
                          'successCriterion': 'Коллега правильно называет основание выбора метода.'} for _ in range(3)],
        'opening': 'В работе рассматривается задача классификации обращений. Цель исследования — сравнить методы решения этой задачи.',
        'closing': 'В проведённом сравнении второй метод показал лучший результат. Вывод ограничен использованной выборкой.',
        'pausePlan': [copy.deepcopy(ACTION) for _ in range(2)],
    }
    rewrite = {'title': 'Следующая версия защиты', 'blocks': [
        {'label': 'Цель', 'text': EVIDENCE['quote'], 'deliveryNote': 'После цели сделайте смысловую паузу.'},
        {'label': 'Ограничения', 'text': 'Проверка статистической значимости не проводилась. Личный вклад — подготовка данных и анализ ошибок классификации.',
         'deliveryNote': 'Отделите ограничение от описания личного вклада.'}],
        'missingFacts': ['Нужно добавить точное значение метрики.'], 'changes': [copy.deepcopy(ACTION) for _ in range(3)]}
    return [diagnosis, coaching, rewrite]


class Provider:
    def __init__(self, replies):
        self.replies = replies
        self.calls = []
        self.config = SimpleNamespace(model='deepseek-flash')
        self.closed = False

    def chat_json(self, prompt, payload, stage):
        self.calls.append({'stage': stage, 'responseId': 'mock-provider-response', 'model': 'deepseek-flash', 'totalTokens': 123})
        return copy.deepcopy(self.replies.pop(0))

    def close(self):
        self.closed = True


class DefensePipelineTests(unittest.TestCase):
    def payload(self):
        return {'whisper_json': {'duration': 90, 'segments': [{'start': 4, 'end': 80, 'text': TEXT}]},
                'target_duration_sec': 120, 'notes': 'Короткий фрагмент защиты ВКР.'}

    def test_full_endpoint_uses_three_stages_and_propagates_measured_evidence(self):
        provider = Provider(outputs())
        with patch.object(app, 'load_config', return_value=provider.config), patch.object(app, 'DeepSeekClient', return_value=provider), TestClient(app.app) as http:
            response = http.post('/report', json=self.payload())
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        defense = data['report']['defense']
        self.assertEqual([call['stage'] for call in defense['provenance']['calls']], ['diagnosis', 'coaching', 'rewrite'])
        self.assertEqual(defense['criteria'][0]['evidence'][0]['startSec'], 4)
        self.assertEqual(defense['delivery']['durationSec'], 90)
        self.assertEqual(defense['rewrite']['estimatedDurationSec'],
                         round(defense['rewrite']['wordCount'] * 60 / defense['delivery']['overallWpm']))
        self.assertEqual(defense['scores']['overall'], 50)
        self.assertEqual(data['report']['terminology']['items'][0]['status'], 'needs_review')
        self.assertTrue(data['report']['terminology']['items'][0]['explanation'])
        self.assertTrue(provider.closed)

    def test_sparse_model_sections_do_not_block_delivery(self):
        provider = Provider([{}, {}, {}])
        with patch.object(app, 'get_workflow', return_value=DefenseWorkflow(provider)), TestClient(app.app) as http:
            response = http.post('/report', json=self.payload())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(provider.calls), 3)
        self.assertIsNone(response.json()['report']['defense']['scores']['overall'])

    def test_original_model_fields_are_saved_without_display_defaults(self):
        replies = outputs()
        replies[0]['additionalObservation'] = 'Нестандартное наблюдение, которое нельзя потерять.'
        expected = copy.deepcopy(dict(zip(('diagnosis', 'coaching', 'rewrite'), replies)))
        result = DefenseWorkflow(Provider(replies)).run(app.ReportRequest(**self.payload()))
        self.assertEqual(result['report']['defense']['modelOutput'], expected)

    def test_model_quotes_are_delivered_without_cross_check_or_repair(self):
        replies = outputs()
        quote = 'Формулировка из ответа DeepSeek.'
        replies[0]['criteria'][0]['evidence'][0] = {'segmentId': 'unknown', 'quote': quote}
        provider = Provider(replies)
        result = DefenseWorkflow(provider).run(app.ReportRequest(**self.payload()))
        evidence = result['report']['defense']['criteria'][0]['evidence'][0]
        self.assertEqual(evidence['quote'], quote)
        self.assertIsNone(evidence['startSec'])
        self.assertEqual(len(provider.calls), 3)

    def test_numbers_do_not_reject_or_regenerate_the_report(self):
        replies = outputs()
        replies[-1]['blocks'][0]['text'] += ' Результаты: 0,7; 100; 3; 9; 6. Один из аспектов работы.'
        provider = Provider(replies)
        result = DefenseWorkflow(provider).run(app.ReportRequest(**self.payload()))
        self.assertIn('0,7; 100; 3; 9; 6', result['report']['next_pitch']['full_text'])
        self.assertEqual(len(provider.calls), 3)

    def test_model_section_lengths_and_criterion_ids_are_not_gates(self):
        replies = outputs()
        replies[0]['executiveSummary'] = 'Краткий вывод.'
        replies[0]['criteria'] = [{'id': 'custom', 'score': 3, 'reasoning': 'Ясно.', 'evidence': [], 'nextStep': 'Уточнить.'}]
        result = DefenseWorkflow(Provider(replies)).run(app.ReportRequest(**self.payload()))
        self.assertEqual(result['report']['defense']['executiveSummary'], 'Краткий вывод.')
        self.assertEqual(result['report']['defense']['criteria'][0]['id'], 'custom')

    def test_short_transcript_is_not_rejected_before_calling_deepseek(self):
        provider = Provider(outputs())
        result = DefenseWorkflow(provider).run(app.ReportRequest(whisper_json={'text': 'Цель моей работы.'}))
        self.assertTrue(result['report']['next_pitch']['full_text'])
        self.assertEqual(len(provider.calls), 3)

    def test_actual_pace_is_not_clamped_and_missing_timing_is_not_invented(self):
        _, _, measured = observations({'text': 'слово ' * 20, 'duration': 60}, 120)
        self.assertEqual(measured['overallWpm'], 20)
        _, _, missing = observations({'text': TEXT}, 120)
        self.assertIsNone(missing['overallWpm'])
        self.assertIsNone(missing['durationSec'])


if __name__ == '__main__':
    unittest.main()
