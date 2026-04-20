"""
Shared pytest fixtures. Creates a minimal working domain model:
 - RUB / USD / EUR with exchange rates
 - MANN, BOSCH brands
 - oil filters / air filters groups
 - OC90 (MANN), BOSCH filter
 - Two client groups: RETAIL, LARGE_WH
 - Retail client in RUB, wholesale in USD
 - Two suppliers (DE in EUR, RU in RUB) with offers
 - Matrix rule for retail + brand rule for wholesale
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest


@pytest.fixture
def domain(db):
    from apps.masterdata.models import (
        Currency, ExchangeRate, Brand, ProductGroup, Product,
        ClientGroup, Client, Supplier, SupplierPrice,
    )
    from apps.pricing.models import (
        RoundingStrategy, PricingRule, PriceRangeMatrix, RuleCoefficients,
    )

    today = date.today()

    rub = Currency.objects.create(code='RUB', name='Рубль')
    usd = Currency.objects.create(code='USD', name='Доллар')
    eur = Currency.objects.create(code='EUR', name='Евро')
    ExchangeRate.objects.create(
        currency=usd, source='CBR', rate=Decimal('95.00'),
        coefficient=Decimal('1.02'), rate_date=today,
    )
    ExchangeRate.objects.create(
        currency=eur, source='CBR', rate=Decimal('102.00'),
        coefficient=Decimal('1.02'), rate_date=today,
    )

    mann = Brand.objects.create(name_normalized='MANN-FILTER', display_name='MANN')
    bosch = Brand.objects.create(name_normalized='BOSCH', display_name='BOSCH')

    root = ProductGroup.objects.create(name='Автозапчасти', parent=None)
    oil = ProductGroup.objects.create(name='Фильтры масляные', parent=root)
    air = ProductGroup.objects.create(name='Фильтры воздушные', parent=root)

    oc90 = Product.objects.create(
        clean_article='OC90', original_article='OC-90',
        brand=mann, product_group=oil, name_short='Фильтр масляный',
    )
    bosch_air = Product.objects.create(
        clean_article='1987302803', original_article='1987302803',
        brand=bosch, product_group=air, name_short='Фильтр воздушный',
    )

    retail_grp = ClientGroup.objects.create(code='RETAIL', name='Розница')
    wh_grp = ClientGroup.objects.create(code='LARGE_WH', name='Крупный опт')

    retail_client = Client.objects.create(
        name='Ivan', client_group=retail_grp, currency=rub,
        credit_limit=Decimal('0'),
    )
    wh_client = Client.objects.create(
        name='Speed', client_group=wh_grp, currency=usd,
        credit_limit=Decimal('50000'),
    )

    sup_de = Supplier.objects.create(
        name='AutoParts Global', currency=eur,
        delivery_days_min=5, delivery_days_max=7,
    )
    sup_ru = Supplier.objects.create(
        name='АвтоТрейд', currency=rub,
        delivery_days_min=1, delivery_days_max=2,
    )

    oc90_de = SupplierPrice.objects.create(
        supplier=sup_de, product=oc90, price=Decimal('3.20'), quantity=500,
    )
    oc90_ru = SupplierPrice.objects.create(
        supplier=sup_ru, product=oc90, price=Decimal('340.00'), quantity=120,
    )
    bosch_de = SupplierPrice.objects.create(
        supplier=sup_de, product=bosch_air, price=Decimal('11.80'), quantity=200,
    )

    psych99 = RoundingStrategy.objects.create(
        code='psych99', name='Психологическое .99', algorithm='psychological_99',
    )
    math_round = RoundingStrategy.objects.create(
        code='math', name='Математическое', algorithm='math',
    )

    # Matrix for retail
    matrix_retail = PricingRule.objects.create(
        name='Матрица — Розница', priority=100, level='matrix',
        client_group=retail_grp, rounding=psych99,
        floor_margin_percent=Decimal('10'),
        ceiling_markup_percent=Decimal('80'),
    )
    for f, t, m in [
        (Decimal('0.01'), Decimal('5.00'), Decimal('50')),
        (Decimal('5.01'), Decimal('20.00'), Decimal('40')),
        (Decimal('20.01'), Decimal('100.00'), Decimal('30')),
        (Decimal('100.01'), Decimal('500.00'), Decimal('22')),
        (Decimal('500.01'), Decimal('99999999'), Decimal('15')),
    ]:
        PriceRangeMatrix.objects.create(
            rule=matrix_retail, price_from=f, price_to=t, markup_percent=m,
        )

    # Brand rule for wholesale MANN
    mann_rule = PricingRule.objects.create(
        name='MANN +22% опт', priority=50, level='brand',
        brand=mann, client_group=wh_grp, markup_percent=Decimal('22'),
        rounding=math_round,
        floor_margin_percent=Decimal('8'),
        ceiling_markup_percent=Decimal('50'),
    )
    RuleCoefficients.objects.create(
        rule=mann_rule,
        delivery_coef=Decimal('1.020'),
        reliability_coef=Decimal('1.000'),
        currency_hedge=Decimal('1.010'),
    )

    return dict(
        rub=rub, usd=usd, eur=eur,
        mann=mann, bosch=bosch,
        oc90=oc90, bosch_air=bosch_air,
        oc90_de=oc90_de, oc90_ru=oc90_ru, bosch_de=bosch_de,
        retail_grp=retail_grp, wh_grp=wh_grp,
        retail=retail_client, wholesale=wh_client,
        sup_de=sup_de, sup_ru=sup_ru,
        matrix_retail=matrix_retail, mann_rule=mann_rule,
    )
