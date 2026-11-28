# SpeechThesis Text Analysis

FastAPI service for `POST /report`. DeepSeek V4.1 Flash is accessed through
the official OpenAI Python SDK with model ID `deepseek-flash` and base URL
`https://api.deepseek.com`. No OpenAI account or GigaChat OAuth is required.

## Научные доклады и проверка терминов

Сервис анализирует репетиции защиты ВКР и НИР: цель, задачи, методы,
результаты, ограничения и ясность изложения. В `report.terminology` возвращаются
`available`, `summary` и `items`. Раздел отображается во вкладке «Научные термины»
и в новом PDF-отчёте. Старые отчёты остаются доступными; для появления проверки
терминов нужно повторно запустить анализ записи.

Для сверки добавьте в **заметки к выступлению** точные определения и источники,
например: `Корреляция — статистическая связь между переменными. Источник: ...`
Укажите реальный учебник, стандарт или публикацию, используемые в вашей работе.
Сервис сохраняет дословное определение из заметок и цитату из распознанной речи.
`correct` и `incorrect` означают оценку соответствия этому определению, а не
независимую проверку источника. Без опорного определения возвращается
`needs_review`; модель не может выдать собственное определение за проверенное.
При расхождении сначала сверяйте транскрипцию с аудио.

Проверка выполняется вместе с паспортом доклада без дополнительного запроса к модели.

## Local Setup

From the repository root, create a Python 3.11 environment:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r speech_analytics/requirements-dev.txt
```

Set `DEEPSEEK_API_KEY` in the ignored root `.env`, following `.env.example`.
Do not commit credentials. Existing process environment variables take priority;
an optional `speech_analytics/.env` takes priority over the repository root file.
The old `GIGACHAT_*` settings are no longer read.

Run the actual service without Docker:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir speech_analytics --host 127.0.0.1 --port 8001
```

The Spring Boot default report URL remains `http://localhost:8001`.
`GET /health` checks HTTP process responsiveness, not account balance or API-key
validity. Model discovery and the live smoke check below verify provider access.
No ASR or voice model is needed for the text-service checks.

## Automated Tests

From `speech_analytics`, using the environment created above:

```powershell
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_*.py" -v
```

These tests make no external calls. They exercise the real OpenAI SDK with a mock
HTTP transport, the FastAPI contract, full synthetic pitch workflow, XML repair,
configuration validation, health responsiveness and safe error mapping.

Provider failures never expose response bodies or API keys to the caller:

| Failure | HTTP Status | Error Code |
| --- | --- | --- |
| Missing/invalid local configuration | 503 | `MODEL_NOT_CONFIGURED` |
| Invalid key or permissions | 424 | `MODEL_AUTHENTICATION_FAILED` |
| Insufficient balance | 424 | `MODEL_INSUFFICIENT_BALANCE` |
| Invalid model/request | 424 | `MODEL_REQUEST_REJECTED` |
| Rate limit | 503 | `MODEL_RATE_LIMITED` |
| Connection failure | 502 | `MODEL_CONNECTION_FAILED` |
| Provider unavailable | 502 | `MODEL_UNAVAILABLE` |
| Request timeout | 504 | `MODEL_TIMEOUT` |
| Empty/truncated output | 502 | `MODEL_EMPTY_RESPONSE` / `MODEL_OUTPUT_TRUNCATED` |

TLS verification stays enabled. `DEEPSEEK_TIMEOUT_SEC` applies to each individual
model request. A report requires several sequential requests, including bounded
format/length repair. There is no SDK retry layer; Spring Boot handles transient
5xx retries. Dependency failures with status 424 are not retried by Java.

## Opt-In Live Check

This command makes paid requests to DeepSeek using only the committed synthetic
pitch fixture. It does not start containers, audio models or persistent services:

```powershell
.\.venv\Scripts\python.exe -B speech_analytics/scripts/smoke_deepseek.py
```

It verifies model discovery, direct chat completion, then the actual `/report`
handler through FastAPI TestClient with a real provider connection. The result
is saved to ignored `speech_analytics/data/deepseek_smoke_report.json`.

To reuse that real result in the Spring Boot application scenario, from
`speechgym-api`:

```powershell
.\mvnw.cmd verify -B -ntp "-Dspeechgym.deepseek.report=../speech_analytics/data/deepseek_smoke_report.json"
```

The optional `DeepSeekScenarioIT` uses H2, test audio/ASR and no voice model. It
registers a user, uploads audio, creates a job, executes both worker stages,
saves the real model result, checks `DONE`, retrieves JSON and parses the PDF.
It makes no additional provider requests and writes the client-facing JSON and
PDF next to the live result. Without the property this one live-artifact test
is skipped; all ordinary tests still run offline.

To exercise the PyQt report tabs using that client-facing JSON, from
`speechlab_pyqt` (with PyQt dependencies installed):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
$env:SPEECHGYM_REPORT_FIXTURE = "../speech_analytics/data/deepseek_api_report.json"
python -B -m unittest discover -s tests -p "test_*.py" -v
```

The optional UI test opens every report tab at widths 1280 and 800, and saves
screenshots beside the ignored result file. It does not contact a backend.

## Provider Documentation

- [First API call and model identifiers](https://api-docs.deepseek.com/)
- [Chat completions](https://api-docs.deepseek.com/api/create-chat-completion/)
- [Thinking mode and OpenAI extra_body](https://api-docs.deepseek.com/guides/thinking_mode/)
- [Model discovery](https://api-docs.deepseek.com/api/list-models/)
