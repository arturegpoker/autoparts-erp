# AutoParts ERP — MVP

Минимально жизнеспособная версия ERP-системы кросс-докинга автозапчастей.
Реализует ядро Smart Pricing Engine + Master Data + загрузчик прайс-листов.

> **Статус**: MVP / proof-of-concept. Не для продакшена как есть — это демонстрация архитектуры и ядра ценообразования.

## Что реализовано

- **Master Data**: товары, бренды, группы товаров, клиенты, группы клиентов, поставщики, валюты
- **Smart Pricing Engine**: 5-уровневая иерархия правил, матрица диапазонов, коэффициенты (доставка, надёжность, валютный hedge), round/floor/ceiling, договорные цены, скидки клиентов, промо-акции
- **Pre-calculation** цен в Redis с TTL и инвалидацией
- **Price breakdown** — пошаговая декомпозиция расчёта для прозрачности
- **Price Intelligence**: загрузчик XLSX-прайсов с маппингом колонок и нормализацией брендов/артикулов
- **REST API** (DRF): поиск товара с ценой, CRUD правил, загрузка прайса
- **Django Admin** для всех сущностей
- **Celery** для фоновых задач (загрузка прайсов, пересчёт кэша)
- **Тесты** на движок расчёта (pytest)

## Что НЕ реализовано (вне MVP)

- WMS, Order Router, Finance & Collections, Claims, BI, Client Portal, Last Mile
- Репрайсер (только заложены таблицы)
- Frontend (только API + Admin)
- Мобильное приложение ТСД
- Интеграция с 1С

## Стек

- Python 3.11+, Django 5.0, DRF 3.14
- PostgreSQL 16, Redis 7
- Celery 5, RabbitMQ 3.12
- Docker Compose
- pytest, pytest-django

## Запуск

```bash
# 1. Поднять инфраструктуру
docker compose up -d

# 2. Применить миграции и засеять демо-данные
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo

# 3. Создать суперпользователя
docker compose exec web python manage.py createsuperuser

# 4. Открыть
# - API:   http://localhost:8000/api/v1/
# - Admin: http://localhost:8000/admin/
```

## Как попробовать

### 1. Посмотреть цену товара для клиента

```bash
curl "http://localhost:8000/api/v1/products/search/?article=OC90&client_id=1"
```

Ответ включает финальную цену и полную декомпозицию расчёта.

### 2. Загрузить прайс-лист

```bash
curl -X POST http://localhost:8000/api/v1/price-intelligence/upload/ \
  -F "supplier_id=1" \
  -F "file=@sample_price.xlsx"
```

### 3. Создать правило ценообразования

Через Django Admin: `/admin/pricing/pricingrule/add/`

## Структура проекта

```
autoparts_erp/
├── config/              # Настройки Django
├── apps/
│   ├── masterdata/      # Товары, бренды, клиенты, поставщики
│   ├── pricing/         # Движок расчёта цен, правила, кэш
│   └── price_intelligence/  # Загрузчик прайсов
├── tests/               # Юнит-тесты на движок
├── scripts/             # Утилиты, демо-данные
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── manage.py
```

## Запуск тестов

```bash
docker compose exec web pytest
```

## Следующие шаги

1. Добавить Order Router (маршрутизация заказов по поставщикам)
2. Реализовать WMS (приёмка, маркировка, кросс-докинг)
3. Разработать frontend (React + DRF)
4. Подключить интеграцию с 1С (отдельный мини-проект)

См. `/docs/roadmap.md` для детального плана.
