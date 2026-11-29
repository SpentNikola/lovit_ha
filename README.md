# Lovit для Home Assistant

Кастомная интеграция Home Assistant, которая показывает **баланс лицевого счёта** интернет-провайдера
[Lovit](https://lk.lovit.ru), стоимость тарифа и прогнозную дату отключения.

Интеграция читает профиль через `lk.lovit.ru/api/profile/home`. Для настройки достаточно
логина и пароля от личного кабинета.

## Возможности

- Сенсор баланса (`sensor.*_balance`) в рублях с device class `monetary` — его можно вывести
  на Lovelace и использовать в автоматизациях, в том числе «низкий баланс».
- Сенсор абонентской платы (`payment`) показывает стоимость тарифа.
- Сенсор «оплачено до» (`paid_till`) с типом `date`: дата, до которой действует оплата
  (в атрибуте `type` — как она получена, например `estimated`).
- Автоматическая повторная авторизация при истечении сессии.
- Поток повторной авторизации (reauth), если пароль в кабинете сменили.
- Настраиваемый интервал опроса (5–1440 минут, по умолчанию 15).
- Поддержка нескольких аккаунтов Lovit одновременно.

## Установка

### HACS (рекомендуется)

1. HACS → «Интеграции» → меню (⋮) → «Пользовательские репозитории».
2. Добавьте URL этого репозитория, категория — **Integration**.
3. Найдите «Lovit» в HACS и установите.
4. Перезапустите Home Assistant.

### Вручную

Скопируйте папку `custom_components/lovit` в `<config>/custom_components/lovit` (в итоге должен
получиться путь `<config>/custom_components/lovit/manifest.json`) и перезапустите Home Assistant.

```
<config>/
└── custom_components/
    └── lovit/
        ├── __init__.py
        ├── binary_sensor.py
        ├── config_flow.py
        ├── const.py
        ├── coordinator.py
        ├── diagnostics.py
        ├── entity.py
        ├── lovit_api.py
        ├── manifest.json
        ├── schema.py
        ├── sensor.py
        ├── strings.json
        └── translations/
            ├── en.json
            └── ru.json
```

## Совместимость

- Home Assistant **2025.1** и новее; API актуальной ветки 2026.10 (probatio) учтён.
- В HA 2026.10 схемы форм переехали с `voluptuous` на `probatio`; модуль
  `schema.py` автоматически выбирает доступный вариант, поэтому интеграция
  работает и на старых, и на новых версиях.
- Python 3.12+ (требование Home Assistant).

## Настройка

1. **Настройки → Устройства и службы → Добавить интеграцию → Lovit**.
2. Введите:
   - **Логин** — номер договора или номер телефона, как на странице входа `lk.lovit.ru/login`;
   - **Пароль** — пароль от личного кабинета.
3. Нажмите «Отправить». Интеграция выполнит реальный вход в кабинет и, если он удался, создаст
   устройство `Lovit <номер>` с сенсорами.

Пароль хранится в `.storage/core.config_entries` в открытом виде — как и у большинства
интеграций, работающих по логину/паролю. Не публикуйте папку `.storage`.

## Сенсоры

| Сущность | Описание | Единица |
| --- | --- | --- |
| `sensor.lovit_<account>_balance` | Текущий баланс лицевого счёта | ₽ |
| `sensor.lovit_<account>_payment` | Абонентская плата | ₽ |
| `sensor.lovit_<account>_paid_till` | Дата, до которой оплачен счёт | дата |
| `sensor.lovit_<account>_days_to_off` | Сохранён для совместимости, состояние `unknown` | д |
| `binary_sensor.lovit_<account>_service_frozen` | Сохранён для совместимости, состояние `unknown` | вкл/выкл |

Атрибуты сенсора баланса:

```yaml
payment: 1100
paid_till: "2026-11-22"
paid_till_type: estimated
```

> `paid_till` соответствует прогнозной дате отключения. Атрибут `type` сенсора содержит `estimated`.
>
> Для `days_to_off`, `frozen`, IP и списка подключений в новом профиле пока нет подтверждённых
> аналогов. Сущности `days_to_off` и `frozen` сохраняют идентификаторы и показывают `unknown`.

## Опции

**Настройки интеграции → Настроить**: интервал обновления в минутах (5–1440, по умолчанию 15).
При истечении токена интеграция автоматически повторяет вход.

## Примеры использования

### Уведомление о низком балансе

```yaml
automation:
  - alias: "Lovit: низкий баланс"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.lovit_1234567_balance
        below: 300
        for: "02:00:00"
    actions:
      - action: notify.mobile_app_phone
        data:
          title: "Lovit: баланс на исходе"
          message: >
            Баланс {{ states('sensor.lovit_1234567_balance') }} ₽,
            абонентская плата {{ state_attr('sensor.lovit_1234567_balance', 'payment') }} ₽.
```

### Напоминание об оплате за 2 дня

Готовый файл: [examples/automation_payment_reminder.yaml](<examples/automation_payment_reminder.yaml>).

```yaml
automation:
  - alias: "Lovit: оплата заканчивается через 2 дня"
    triggers:
      - trigger: time
        at: "10:00:00"
      - trigger: homeassistant
        event: start
    conditions:
      - condition: template
        value_template: >-
          {% set paid_till = states('sensor.lovit_1234567_paid_till') %}
          {{ paid_till == (now() + timedelta(days=2)).date() | string }}
    actions:
      - action: notify.mobile_app_phone
        data:
          title: "Lovit: оплата заканчивается"
          message: >-
            {%- set paid_till = states('sensor.lovit_1234567_paid_till') -%}
            {%- set paid_till_date = strptime(paid_till, '%Y-%m-%d', none) -%}
            Оплата интернета действует до
            {{ paid_till_date.strftime('%d.%m.%Y') if paid_till_date else paid_till }}
            — осталось 2 дня.
            Баланс: {{ states('sensor.lovit_1234567_balance') }} ₽.
    mode: single
```

Сенсор `paid_till` — дата (`device_class: date`, значение `datetime.date`), но состояние
любой сущности в Home Assistant хранится строкой, поэтому в шаблонах она приходит как
`"2026-11-24"`. В примерах используется `strptime(paid_till, '%Y-%m-%d')`, который сразу
возвращает `datetime`; `as_datetime()` на дату без времени возвращает `None`.

Условие сравнивает дату сенсора с датой «через 2 дня», поэтому напоминание приходит ровно
за два дня до окончания оплаты, а не каждый день. Триггер `homeassistant start` нужен, чтобы
не пропустить напоминание, если Home Assistant был выключен в 10:00 (при перезапуске в этот
же день уведомление может прийти повторно — это ожидаемо). Мобильное приложение можно
заменить на `persistent_notification.create` — вариант есть в файле примера.

### Карточка «Оплата Lovit»

Готовый файл: [examples/card_lovit_payment.yaml](<examples/card_lovit_payment.yaml>) —
вставьте его в Lovelace через «Добавить карточку → вручную». Карточка показывает дату оплаты
и баланс; когда до окончания остаётся 2 дня или меньше (или оплата уже просрочена), заголовок
меняется на предупреждение.

```yaml
type: markdown
title: Lovit — оплата
content: |
  {% set paid_till = states('sensor.lovit_1234567_paid_till') %}
  {% set balance = states('sensor.lovit_1234567_balance') %}
  {% set paid_till_date = strptime(paid_till, '%Y-%m-%d', none) %}
  {% if paid_till_date is none %}
  ⚠️ Нет данных об оплате. Баланс: **{{ balance }} ₽**
  {% else %}
  {% set days_left = (paid_till_date.date() - now().date()).days %}
  {% if days_left < 0 %}
  ## ⛔ Оплата просрочена

  Оплата закончилась **{{ paid_till_date.strftime('%d.%m.%Y') }}** ({{ -days_left }} дн. назад).
  {% elif days_left == 0 %}
  ## ⚠️ Оплата заканчивается сегодня

  Последний день оплаты — **{{ paid_till_date.strftime('%d.%m.%Y') }}**.
  {% elif days_left <= 2 %}
  ## ⚠️ Оплата заканчивается через {{ days_left }} {{ 'день' if days_left == 1 else 'дня' }}

  Оплачено до **{{ paid_till_date.strftime('%d.%m.%Y') }}**.
  {% else %}
  ## ✅ Оплачено до {{ paid_till_date.strftime('%d.%m.%Y') }}

  Осталось {{ days_left }} дн.
  {% endif %}

  Баланс: **{{ balance }} ₽**
  {% endif %}
```

Сама карточка уведомлений не отправляет — за оповещение отвечает автоматизация выше,
а карточка визуально подсвечивает приближение даты оплаты.

### Датчик на панель

```yaml
type: entities
title: Интернет Lovit
entities:
  - entity: sensor.lovit_1234567_balance
    name: Баланс
  - entity: sensor.lovit_1234567_payment
    name: Абонплата
  - entity: sensor.lovit_1234567_paid_till
    name: Оплачено до
```

## Как это работает

1. Интеграция отправляет логин и пароль в `POST /api/auth/login` и получает токен.
2. `GET /api/profile/home` с этим токеном возвращает профиль основного договора.
3. Если токен истёк, интеграция входит повторно. Если Lovit отклоняет логин или пароль,
   Home Assistant предлагает обновить учётные данные.

Токен хранится в памяти Home Assistant.

## Отладка

Включите подробный лог:

```yaml
logger:
  default: warning
  logs:
    custom_components.lovit: debug
```

Диагностику можно скачать в интерфейсе: **Настройки → Устройства и службы → Lovit →
⋮ → Скачать диагностику**. Пароль в неё не попадает.

Типичные проблемы:

| Симптом | Причина и решение |
| --- | --- |
| `invalid_auth` при настройке | Неверный логин/пароль, либо вход в кабинет требует подтверждения по SMS. Проверьте вход на `lk.lovit.ru` в браузере. |
| `cannot_connect` | Нет доступа к `lk.lovit.ru` из контейнера/хоста Home Assistant (DNS, файрвол, блокировка по геолокации). |
| Сенсоры `unknown` после обновления | API изменил формат ответа — приложите диагностику интеграции к issue. |
| Сущности не появились | Проверьте, что папка называется именно `lovit`, и перезапустите Home Assistant. |

## Ограничения и дисклеймер

- API личного кабинета **неофициальный** и может измениться в любой момент; интеграция
  не связана с Lovit.
- Вход по коду из SMS / двухфакторная аутентификация не поддерживаются.
- Интеграция только читает данные: платежи, смена тарифа и прочие действия не выполняются.
- Данные учётной записи хранятся в конфигурации Home Assistant; используйте бэкапы осознанно.

## Лицензия

MIT
