# Локальная модель без оплаты API

Профиль `operator_unmetered_local` в API0.14 позволяет администратору явно
задать нулевой тариф API. Стоимость компьютера, GPU, электричества и времени
при этом не измеряется. Чтение ответа не становится окончательным счётом
или подтверждением правильности ответа.

## Linux с Docker Compose

В установочном архиве для организации есть готовый профиль Qwen2.5 1.5B.
Compose скачивает и проверяет веса, запускает модель на CPU и даёт
исполнителю доступ к ней через loopback. Ключ модели не нужен. Порядок
установки описан в `docs/ORGANIZATION-BUNDLE.md` архива.

## Установка с отдельным сервером модели

Установите и запустите управляемый вами локальный сервер модели на
`127.0.0.1`. Нужен совместимый endpoint `/v1/chat/completions` и конкретная
уже установленная модель. Веса и сервер модели не входят в пакет RunVerge.
Не включайте облачную маршрутизацию, если нужен полностью локальный режим:
сам loopback-адрес не доказывает отсутствие обращения к платному поставщику.

В кандидате beta.1 команда `prepare-model` создаёт приватный профиль для
уже скачанной модели Ollama. Укажите свою организацию и имя с тегом из
`ollama list`. Флаг `--local-zero-tariff` означает, что вы контролируете
сервер, модель хранится локально и облачная маршрутизация отключена.

```sh
/absolute/installation/bin/platform prepare-model --provider ollama --local-zero-tariff \
  --organization-id YOUR_ORGANIZATION_ID --model NAME:TAG --out /absolute/private/local-model.json
```

По умолчанию используется порт 11434 на этом компьютере. Если Ollama слушает
другой порт, добавьте `--port`. Команда работает без запроса к модели и
сохраняет профиль в новый файл. Для медленной модели можно увеличить время
ожидания через `--timeout-seconds` (от 1 до 600, по умолчанию 60). Для других
ограничений используйте `--max-input-tokens` и `--max-output-tokens` либо
подготовьте приватный файл вручную по примеру ниже.

Для коротких задач на совместимой модели с режимом рассуждения можно
добавить `--disable-thinking` при подготовке профиля. RunVerge тогда
запрашивает прямой ответ через `reasoning_effort`. [Справка Ollama](https://docs.ollama.com/api/openai-compatibility)

```json
{
  "id": "local_qwen",
  "organization_id": "YOUR_ORGANIZATION_ID",
  "version": 1,
  "model": "qwen2.5:1.5b",
  "accounting_mode": "operator_unmetered_local",
  "provider_account": "owned-local-model",
  "price_version": "operator-zero-api-v1",
  "endpoint": "http://127.0.0.1:11434/v1/chat/completions",
  "credential_environment": "PLATFORM_MODEL_KEY_LOCAL",
  "max_charge_microusd": 0,
  "input_microusd_per_million": 0,
  "output_microusd_per_million": 0,
  "fixed_microusd": 0,
  "max_input_tokens": 4096,
  "max_input_bytes": 16384,
  "max_output_tokens": 256,
  "max_output_bytes": 16384,
  "timeout_milliseconds": 60000,
  "token_limit_field": "max_tokens",
  "allow_insecure_loopback": true,
  "bound_assumptions": "Operator declares zero API tariff for owned local inference. Hardware and electricity costs are unmeasured; input token bound is an assumption, not inferred from bytes.",
  "active": true
}
```

Установите профиль через готовый бинарный файл:

```sh
/absolute/installation/bin/platform install-model --file /absolute/private/local-model.json
```

`DATABASE_URL` задаётся приватно для выбранной базы. Worker получает значение
переменной `PLATFORM_MODEL_KEY_LOCAL` отдельно от профиля. Если локальный
сервер игнорирует Bearer, используйте явно не секретную локальную строку;
она не создаёт аутентификацию. Сервер с настоящей проверкой ключа требует
своего действительного ключа. Текущий интерфейс worker всё ещё требует эту
переменную и для локального сервера без Bearer-аутентификации.

Выберите модель при создании агента и опубликуйте его версию. В форме
показываются тариф и ограничения. При создании задачи задайте число попыток
и общий срок. Денежный бюджет остаётся положительным: он также ограничивает
платные инструменты и подзадачи. Новый тариф требует новой версии профиля;
ранние задачи сохраняют прежнюю привязку и не переводятся на него автоматически.

## Какие ограничения действуют

- Входной запрос ограничен байтами; граница входных токенов — предположение
  профиля. Сервер получает запрашиваемый предел выходных токенов; ответ и
  возвращённое usage проверяются перед сохранением.
- Ограничены размер сохраняемого результата, время ожидания, число попыток,
  модельных ходов и инструментальных действий, общий срок задачи.
- Финансовые блокировки и отзыв доступа действуют и при нулевом тарифе.
  Платные инструменты сохраняют собственные тарифы и общий бюджет дерева.
- `worker --concurrency` ограничивает этот процесс worker. Настройки
  параллельности локального сервера задаются отдельно. Глобальная физическая
  квота CPU/GPU/памяти пока не реализована; timeout клиента не доказывает,
  что вычисление на сервере остановилось.

## Что означает неизвестная операция с суммой 0

RunVerge сохраняет идентичность попытки и нулевой резерв до вызова.
Состояние `unknown` не исчезает от нулевой суммы. Счётчик ожидающих сверки
операций учитывает всю задачу с подзадачами и все страницы. Поэтому денежный
итог 0 может соседствовать с ненулевым счётчиком. Потерянный ответ не вызывает
автоматический повтор. Новая попытка требует отдельного явного согласия и
не сбрасывает счётчики или историю.

Эта инструкция относится к ограниченному локальному профилю. Установка
корпоративного общего inference-сервера, учёт аппаратных затрат, жёсткие
ресурсные квоты и production-восстановление остаются отдельными работами.

## Профиль проверенного командного примера alpha.6

В установленном Linux amd64 приложении проверены две попытки команды с
`qwen2.5:7b` через Ollama 0.40.11. Веса и конфигурация модели занимали
4 683 087 332 байта. Они не входят в дистрибутив RunVerge и автоматически не
скачиваются. Это проверка конкретного сценария, а не рекомендация минимального
оборудования или гарантия качества: модель придумала контакт, а проверяющий
агент этого не заметил.

Чтобы воспроизвести параметры подключения, в полном JSON-примере выше замените
`model` на `qwen2.5:7b`, `max_input_tokens` на `8192`, `max_input_bytes` на `65536`,
`max_output_tokens` на `384` и `timeout_milliseconds` на `180000`. Сохраните свои
организацию, endpoint и имя переменной ключа. Сначала отдельно установите модель
в выбранный вами сервер; регистрация профиля её не скачивает. Для изменения
существующего подключения используйте новую версию по контракту конфигурации;
для первой установки выберите новый профиль. Тайм-аут клиента не гарантирует
остановку вычисления на сервере модели.

## Change the response limit in an installed team

For the bundled Qwen CPU model, an organization owner can select a maximum of 256 or 1024 output tokens in Workspace. The longer setting uses the same local model and can take longer. These settings are available when the installer has enrolled the two Qwen destinations. The default is 256 tokens.

1. In organization configuration, create a plan and select one Qwen destination. Pick **Qwen · 1024 tokens** for a longer document or **Qwen · 256 tokens** for short answers. Keep the new version enabled.
2. Check the current resource version, enter a reason and save the plan. Validate it, approve the change as owner and apply it. Applying the plan does not send anything to the model.
3. Create a new task with the published Qwen agent. The task records the new connection version. Completed tasks retain their original version, output and decision history.

If an earlier task or team using the active version is still open, finish its review first. A running connection check must also finish before the preset can change. Applying the plan again after the pending work finishes is safe while the plan remains valid.
