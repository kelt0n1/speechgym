"""Real audio -> ASR -> DeepSeek -> voice -> PostgreSQL artifacts -> JSON/PDF.

Creates one temporary test account/session. Calls the actual configured model.
Does not print credentials; saves evidence to the ignored data directory.
"""
import argparse
import json
import mimetypes
from pathlib import Path
import time
import uuid

import httpx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio', required=True, type=Path)
    parser.add_argument('--notes', type=Path, help='Optional UTF-8 scientific glossary/context appended to the test notes')
    parser.add_argument('--base-url', default='http://127.0.0.1:8080')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'data' / 'defense-e2e')
    parser.add_argument('--timeout', type=int, default=1800)
    parser.add_argument('--require-voice', action='store_true', help='Require a successful acoustic analysis for files with speech')
    args = parser.parse_args()
    http = httpx.Client(timeout=30)
    base = args.base_url.rstrip('/')
    ready_deadline = time.monotonic() + 120
    while True:
        try:
            health = http.get(base + '/actuator/health', timeout=3)
            if health.status_code == 200 and health.json().get('status') == 'UP':
                break
        except (httpx.HTTPError, ValueError):
            pass
        if time.monotonic() >= ready_deadline:
            raise TimeoutError('API did not become healthy within 120 seconds')
        time.sleep(1)

    def request(method, path, **kwargs):
        response = http.request(method, base + path, timeout=30, **kwargs)
        if response.status_code >= 400:
            raise RuntimeError(f'{method} {path}: HTTP {response.status_code}; {response.text[:500]}')
        return response.json() if response.content else {}

    stamp = uuid.uuid4().hex
    password = uuid.uuid4().hex + 'Aa1!'
    email = f'defense-e2e-{stamp}@example.com'
    request('POST', '/api/v1/auth/register', json={'email': email, 'password': password, 'fullName': 'Тест защиты ВКР'})
    auth = request('POST', '/api/v1/auth/login', json={'email': email, 'password': password})
    http.headers['Authorization'] = 'Bearer ' + auth['accessToken']
    notes = ('Синтетический учебный пример для проверки обработки аудио. Записан короткий фрагмент защиты ВКР, '
             'не полный доклад. Комиссия знакома с базовой статистикой, но не с обработкой текста. '
             'Объясните F1-меру, отложенную выборку, ограничения сравнения и личный вклад. '
             'Вымышленные данные примера не нужно принимать за реальный научный результат.')
    if args.notes:
        notes += '\n\n' + args.notes.read_text(encoding='utf-8')
    session = request('POST', '/api/v1/sessions', headers={'Idempotency-Key': str(uuid.uuid4())}, json={
        'title': 'Сквозной тест: защита ВКР о классификации обращений', 'goal': 'Защита ВКР',
        'scenario': 'THESIS_DEFENSE', 'languageCode': 'ru', 'audienceType': 'Государственная экзаменационная комиссия',
        'durationTargetSeconds': 120, 'presentationStyle': 'Научный доклад', 'notes': notes,
        'difficultyLevel': 'INTERMEDIATE', 'coachingMode': 'BALANCED'})
    session_id = session['sessionId']
    assert session['notes'] == notes
    with args.audio.open('rb') as audio:
        upload = request('POST', f'/api/v1/sessions/{session_id}/uploads', files={'file': (args.audio.name, audio, mimetypes.guess_type(args.audio.name)[0] or 'application/octet-stream')})
    job = request('POST', f'/api/v1/sessions/{session_id}/jobs', headers={'Idempotency-Key': str(uuid.uuid4())},
                  json={'uploadId': upload['uploadId'], 'options': {'targetDurationSec': 120, 'notes': notes}})
    job_id = job['jobId']
    print('Submitted real audio:', args.audio.name, 'job:', job_id, flush=True)
    deadline = time.monotonic() + args.timeout
    previous = None
    while time.monotonic() < deadline:
        status = request('GET', f'/api/v1/jobs/{job_id}')
        stage = status.get('status')
        if stage != previous:
            print('Stage:', stage, 'progress:', status.get('progress'), flush=True)
            previous = stage
        if stage == 'FAILED':
            raise RuntimeError('Pipeline failed: ' + str(status.get('errorMessage')))
        if stage == 'DONE':
            break
        time.sleep(3)
    else:
        raise TimeoutError('Pipeline did not complete within timeout')
    reports = request('GET', f'/api/v1/sessions/{session_id}/reports')
    report = next(item for item in reports if item['jobId'] == job_id)
    defense = report['defenseAnalysis']
    assert defense['schemaVersion'] == 'defense-v2.0'
    assert report['modelOutput']
    assert report['modelOutput'] == defense['modelOutput']
    if defense['delivery']['overallWpm'] is not None:
        assert abs(report['paceWpm'] - defense['delivery']['overallWpm']) <= 1
    calls = defense['provenance']['calls']
    assert {c['stage'] for c in calls} == {'diagnosis', 'coaching', 'rewrite'}
    assert all(c['responseId'] and c['totalTokens'] > 0 for c in calls)
    voice_segments = (report['voiceAnalysis'].get('diagnostics') or {}).get('segmentsUsed') or 0
    if args.require_voice:
        assert report['voiceAnalysis']['available'], report['voiceAnalysis']
        assert voice_segments > 0
    pdf = http.get(base + f"/api/v1/reports/{report['reportId']}/pdf", timeout=30)
    pdf.raise_for_status()
    assert pdf.content.startswith(b'%PDF') and len(pdf.content) > 10000
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    (args.output / 'report.pdf').write_bytes(pdf.content)
    (args.output / 'job.json').write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding='utf-8')
    print('PASS: full pipeline; tokens:', defense['provenance']['totalTokens'], 'terms:', len(report['terminology']['items']),
          'voice segments:', voice_segments, 'PDF bytes:', len(pdf.content), flush=True)
    print('Evidence saved to:', args.output, flush=True)
    http.close()


if __name__ == '__main__':
    main()
