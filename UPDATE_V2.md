# Обновление MVP → v2

Это второй этап. Добавлены Order Router (распределение заказов по поставщикам),
API заказов с автоматическим расчётом цен, Dashboard, тесты. Плюс исправлено
3 известных бага в Pricing Engine.

## Что нового

### 1. Новое приложение `apps/orders/`
- **Модели**: Order, OrderItem, PurchaseOrder, PurchaseOrderItem, OrderStatusLog
- **Smart Order Router** (`router.py`) — распределение заказа по поставщикам:
  - учитывает валюты: 3.20 EUR vs 340 RUB сравниваются корректно через курсы
  - умеет split между несколькими поставщиками при нехватке у одного
  - атомарная транзакция, идемпотентность (повторный вызов не создаёт дубли)
  - полная трассируемость: PurchaseOrderItem ссылается на OrderItem
- **API**:
  - `GET/POST /api/v1/orders/` — список и создание
  - `POST /api/v1/orders/` с `{client, items}` автоматически считает цены через PricingEngine
  - `POST /api/v1/orders/{id}/distribute/` — запустить Order Router
  - `POST /api/v1/orders/{id}/change_status/` — смена статуса с логом
  - `GET /api/v1/purchase-orders/` — список заказов поставщикам
  - `GET /api/v1/dashboard/` — агрегаты: товары, клиенты, заказы, суммы
- **Admin** для всех моделей с inline-редактированием позиций

### 2. Исправлены 3 бага Pricing Engine
- **Redis-кэш теперь используется на чтение** — параметр `use_cache=True` по умолчанию
- **PriceHistory логирует изменения цен** — только если цена реально изменилась
- **`precalculate_for_product` корректно выбирает поставщика** — с пересчётом валют для каждого клиента
- Добавлен метод `PricingEngine.invalidate_product(id)` для ручного сброса кэша

### 3. Починен баг админки
`ClientGroupAdmin` получил `search_fields` — теперь `PricingRuleAdmin` не падает
с E040 при запуске проверки Django.

### 4. Тесты
- `tests/test_engine.py` — 5 тестов Pricing Engine
- `tests/test_router.py` — 5 тестов Order Router
- `conftest.py` — SQLite in-memory, для быстрого локального прогона
- Запуск: `docker compose exec web pytest`

### 5. seed_demo
Создаёт 2 демо-заказа при первом запуске (чтобы дашборд был не пустой).

---

## Как применить обновление на Windows

### Шаг 1. Распакуй архив

Распакуй `autoparts_erp_v2.zip` куда удобно (например, на рабочий стол).
Получишь папку `autoparts_erp` — это **полная версия проекта**, а не инкремент.

### Шаг 2. Замени файлы в своём репозитории

У тебя уже есть папка `D:\Проекты ии\ERP claude\autoparts_erp\autoparts_erp`
с предыдущей версией, подключённая к GitHub.

**Самый простой способ** — просто скопируй все файлы из нового архива поверх старых,
подтвердив замену. Папку `.git` трогать не нужно (её в архиве и нет, поэтому
git-история у тебя не пострадает).

### Шаг 3. Останови текущие контейнеры

В терминале, в папке проекта:

```
docker compose down
```

### Шаг 4. Пересобери образ

Важно: `requirements.txt` не изменился, так что `--build` строго говоря не нужен,
но сделаем ради перестраховки:

```
docker compose up -d --build
```

Подожди 30-60 секунд, пока все сервисы поднимутся.

### Шаг 5. Создай миграции для нового приложения

У нас новые модели в `apps/orders/` — Django должен узнать о них:

```
docker compose exec web python manage.py makemigrations orders
```

Ожидаемый вывод:
```
Migrations for 'orders':
  apps/orders/migrations/0001_initial.py
    - Create model Order
    - Create model PurchaseOrder
    - Create model OrderItem
    - Create model OrderStatusLog
    - Create model PurchaseOrderItem
```

### Шаг 6. Примени все миграции

```
docker compose exec web python manage.py migrate
```

Должны пройти миграции `orders`. Если предыдущие `masterdata`, `pricing`,
`price_intelligence` тоже нужны — Django применит и их.

### Шаг 7. Пересей демо-данные

Чтобы появились демо-заказы и дашборд был живой:

```
docker compose exec web python manage.py seed_demo
```

### Шаг 8. Прогон тестов

```
docker compose exec web pytest
```

Ожидаешь 10 зелёных тестов (5 engine + 5 router).

Если покажет ошибки — пришли мне вывод, разберём.

### Шаг 9. Открой в браузере

- **Дашборд API**: http://localhost:8000/api/v1/dashboard/
- **Заказы**: http://localhost:8000/api/v1/orders/
- **Закупки**: http://localhost:8000/api/v1/purchase-orders/
- **Admin → Orders**: http://localhost:8000/admin/orders/order/

### Шаг 10. Попробуй Order Router вживую

Создай заказ через API (замени `<client_id>` и `<product_id>` на реальные из твоей БД):

```bash
curl -X POST http://localhost:8000/api/v1/orders/ \
  -H "Content-Type: application/json" \
  -d '{
    "client": 1,
    "items": [
      {"product": 1, "quantity": 50},
      {"product": 2, "quantity": 10}
    ]
  }'
```

API сам рассчитает цены через PricingEngine (с breakdown для каждой позиции).

Затем распредели заказ по поставщикам:

```bash
curl -X POST http://localhost:8000/api/v1/orders/1/distribute/
```

В ответе увидишь созданные PurchaseOrder и shortage (если чего-то не хватило).

---

## Закоммитить в Git

Когда убедишься, что всё работает:

```
git add .
git commit -m "v2: Order Router, Dashboard API, tests, fixes"
git push
```

На GitHub Actions подтянется CI и прогонит тесты автоматически.

---

## Если что-то пошло не так

**Ошибка "No changes detected" при makemigrations** — значит приложение не
зарегистрировано в `settings.py`. Проверь, что в `INSTALLED_APPS` есть
`'apps.orders'`.

**Ошибка "cannot import orders.urls"** — проверь, что в `config/urls.py`
есть строка:
```python
path('api/v1/', include('apps.orders.urls')),
```

**Тесты падают с "No module named 'pytest'"** — зависимость уже в
`requirements.txt`, но образ не был пересобран. Выполни:
```
docker compose down
docker compose up -d --build
```

**В админке не видно раздела "Orders"** — перезапусти web-контейнер:
```
docker compose restart web
```
