"""Render saved model content without generated advice or missing-data messages."""
import json
import re

LABELS = {
    'diagnosis': 'Разбор выступления', 'coaching': 'Подготовка к защите', 'rewrite': 'Следующая версия',
    'executiveSummary': 'Разбор доклада', 'researchStory': 'Логика исследования',
    'readinessSummary': 'Готовность выступления', 'strengths': 'Сильные стороны',
    'criteria': 'Критерии', 'structure': 'Структура', 'priorityActions': 'Приоритетные правки',
    'terminology': 'Научные термины', 'terminologySummary': 'Разбор терминов',
    'deliveryAdvice': 'Темп и ясность речи', 'missingInformation': 'Что дополнить',
    'questions': 'Вопросы комиссии', 'rehearsalPlan': 'План репетиции', 'opening': 'Вступление',
    'closing': 'Завершение', 'pausePlan': 'Паузы и акценты', 'blocks': 'Текст выступления',
    'missingFacts': 'Что дополнить', 'changes': 'Изменения', 'title': 'Название', 'label': 'Раздел',
    'text': 'Текст', 'rawText': 'Подготовка к защите', 'unstructuredText': '',
    'score': 'Оценка', 'reasoning': 'Обоснование', 'evidence': 'Фрагменты записи',
    'quote': 'Цитата', 'nextStep': 'Следующая правка', 'status': 'Статус',
    'diagnosis': 'Разбор', 'improvement': 'Как улучшить', 'priority': 'Приоритет',
    'problem': 'Что исправить', 'whyItMatters': 'Почему это важно', 'action': 'Что изменить',
    'successCriterion': 'Критерий результата', 'term': 'Термин', 'issue': 'Замечание',
    'explanation': 'Пояснение', 'definition': 'Определение', 'referenceQuote': 'Опорное определение',
    'suggestion': 'Рекомендация', 'question': 'Вопрос', 'whyAsked': 'Почему могут спросить',
    'answerStrategy': 'Как построить ответ', 'needsPreparation': 'Что подготовить',
    'instruction': 'Упражнение', 'minutes': 'Время, мин', 'deliveryNote': 'При репетиции',
    'passport_pitch': 'Разбор выступления', 'next_pitch': 'Следующая версия',
    'recommendations': 'Рекомендации', 'summary': 'Выводы', 'items': 'Термины',
    'blockers': 'Что исправить', 'next_version_changes': 'Следующие правки',
    'full_text': 'Текст выступления', 'fullText': 'Текст выступления', 'content': 'Текст',
    'before': 'Исходный фрагмент', 'after': 'Предложенная правка',
    'why_before_weaker': 'Причина правки', 'why_after_better': 'Что улучшится',
    'beforeWeaker': 'Причина правки', 'whyBeforeWeaker': 'Причина правки',
    'whyAfterBetter': 'Что улучшится', 'audience_effect': 'Эффект для аудитории',
    'audienceEffect': 'Эффект для аудитории', 'understands_better': 'Что станет понятнее',
    'understandsBetter': 'Что станет понятнее', 'feels_more': 'Восприятие', 'feelsMore': 'Восприятие',
    'source': 'Источник', 'note': 'Примечание', 'id': 'Критерий', 'segmentId': 'Фрагмент записи',
    'nextVersionChanges': 'Следующие правки', 'recommendationsSummary': 'Рекомендации',
    'whyOldWasWeaker': 'Причина правки', 'whyNewIsBetter': 'Что улучшится',
    'whatAudienceUnderstands': 'Что станет понятнее', 'whatAudienceFeels': 'Восприятие', 'section': 'Раздел',
}
VALUES = {
    'critical': 'Критично', 'high': 'Высокий', 'medium': 'Средний', 'low': 'Низкий',
    'present': 'Раскрыто', 'unclear': 'Нужно уточнить', 'missing': 'Не раскрыто',
    'consistent': 'Употреблено последовательно', 'meaning_error': 'Ошибка значения',
    'undefined': 'Не объяснено', 'ambiguous': 'Неоднозначно', 'asr_suspected': 'Возможная ошибка распознавания',
    'correct': 'Корректно', 'incorrect': 'Есть расхождение', 'needs_review': 'Требует проверки',
    'research_question': 'Проблема и цель', 'structure': 'Структура',
    'methods_evidence': 'Методы и результаты', 'contribution_limits': 'Вклад и ограничения',
    'terminology': 'Терминология', 'spoken_clarity': 'Ясность речи',
}
DIAGNOSIS_KEYS = ('executiveSummary', 'researchStory', 'readinessSummary', 'strengths', 'criteria',
                  'structure', 'priorityActions', 'terminologySummary', 'terminology', 'deliveryAdvice', 'missingInformation')
SERVICE_KEYS = {'schemaVersion', 'delivery', 'sources', 'provenance', 'scores', 'scoreNote', 'limitations',
                'wordCount', 'estimatedDurationSec', 'timingNote', 'available', 'startSec', 'endSec'}
DISPLAY_KEYS = {'available'}


def label(key):
    return LABELS.get(key, re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', str(key)).replace('_', ' '))


def has_content(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(has_content(v) for k, v in value.items() if k not in DISPLAY_KEYS)
    if isinstance(value, list):
        return any(has_content(item) for item in value)
    return True


def model_sections(data):
    """Return only real saved text; accept both current and historical API payloads."""
    defense = data.get('defenseAnalysis') or {}
    output = data.get('modelOutput') or defense.get('modelOutput')
    if not output and defense:
        output = {'diagnosis': {k: v for k, v in defense.items() if k not in SERVICE_KEYS | {'coaching','rewrite','modelOutput'}},
                  'coaching': defense.get('coaching'), 'rewrite': {k:v for k,v in (defense.get('rewrite') or {}).items() if k not in SERVICE_KEYS}}
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except (ValueError, TypeError):
            pass
    if isinstance(output, dict) and 'report' in output:
        output = output['report']
    if isinstance(output, dict) and isinstance(output.get('defense'), dict) and output['defense']:
        return model_sections({'defenseAnalysis': output['defense']})
    if isinstance(output, dict) and any(k in output for k in ('diagnosis', 'coaching', 'rewrite')):
        stages = [('passport', 'Разбор выступления', output.get('diagnosis')),
                  ('preparation', 'Подготовка к защите', output.get('coaching')),
                  ('newVersion', 'Следующая версия', output.get('rewrite'))]
        extra = {k: v for k, v in output.items() if k not in ('diagnosis', 'coaching', 'rewrite')}
        if has_content(extra):
            stages.append(('extra', 'Дополнительно', extra))
    elif output:
        stages = [('passport', 'Разбор выступления', output)]
    else:
        overview = {key: data.get(key) for key in ('strengths', 'blockers', 'nextVersionChanges')}
        stages = [('passport', 'Разбор выступления', overview),
                  ('newVersion', 'Следующая версия', data.get('nextVersion')),
                  ('recommendations', 'Рекомендации', {'summary': data.get('recommendationsSummary'),
                                                        'changes': data.get('recommendations')}),
                  ('terminology', 'Научные термины', data.get('terminology'))]
    return [(key, title, value) for key, title, value in stages if has_content(value)]


def lines(value):
    if isinstance(value, dict):
        result = []
        for key, child in value.items():
            if key in DISPLAY_KEYS or not has_content(child):
                continue
            rendered = lines(child)
            heading = label(key)
            if isinstance(child, (dict, list)):
                result.extend(([heading] if heading else []) + rendered)
            else:
                result.extend([f'{heading}: {rendered[0]}' if heading else rendered[0]])
        return result
    if isinstance(value, list):
        result = []
        for index, item in enumerate(value, 1):
            if has_content(item):
                text = '\n'.join(lines(item))
                result.append(f'{index}. {text}')
        return result
    if value is None:
        return []
    if isinstance(value, bool):
        return ['Да' if value else 'Нет']
    return [VALUES.get(value, value) if isinstance(value, str) else str(value)]


def blocks(value):
    if not isinstance(value, dict):
        return [('', lines(value))] if has_content(value) else []
    result = []
    for key, child in value.items():
        if key in DISPLAY_KEYS or not has_content(child):
            continue
        if isinstance(child, list) and child and all(isinstance(item, dict) for item in child):
            for item in child:
                title_key = next((k for k in ('title', 'term', 'label', 'question', 'section') if has_content(item.get(k))), None)
                title = str(item[title_key]) if title_key else label(key)
                body = {k: v for k, v in item.items() if k != title_key}
                if lines(body):
                    result.append((title, lines(body)))
                elif title_key:
                    result.append(('', [title]))
        else:
            result.append((label(key), lines(child)))
    return result
