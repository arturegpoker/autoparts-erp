"""
Seeds the database with realistic demo data to make the MVP demoable immediately.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.masterdata.models import (
    Currency, ExchangeRate, Brand, ProductGroup, Product,
    ClientGroup, Client, Supplier, SupplierPrice,
)
from apps.pricing.models import (
    RoundingStrategy, PricingRule, PriceRangeMatrix, RuleCoefficients,
    ContractPrice, PromoCampaign, PromoItem,
)


class Command(BaseCommand):
    help = 'Load demo data: currencies, brands, products, clients, suppliers, pricing rules'

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write('Seeding demo data...')

        # Currencies
        rub, _ = Currency.objects.get_or_create(code='RUB', defaults={'name': 'Рубль'})
        usd, _ = Currency.objects.get_or_create(code='USD', defaults={'name': 'Доллар США'})
        eur, _ = Currency.objects.get_or_create(code='EUR', defaults={'name': 'Евро'})

        today = date.today()
        ExchangeRate.objects.update_or_create(
            currency=usd, source='CBR', rate_date=today,
            defaults={'rate': Decimal('95.00'), 'coefficient': Decimal('1.02')},
        )
        ExchangeRate.objects.update_or_create(
            currency=eur, source='CBR', rate_date=today,
            defaults={'rate': Decimal('102.00'), 'coefficient': Decimal('1.02')},
        )

        # Brands
        mann, _ = Brand.objects.get_or_create(
            name_normalized='MANN-FILTER',
            defaults={'display_name': 'MANN-FILTER',
                      'synonyms': ['MANN', 'MANNFILTER']}
        )
        bosch, _ = Brand.objects.get_or_create(
            name_normalized='BOSCH',
            defaults={'display_name': 'BOSCH',
                      'synonyms': ['БОШЬ', 'ROBERT BOSCH', 'БОШ']}
        )
        mahle, _ = Brand.objects.get_or_create(
            name_normalized='MAHLE',
            defaults={'display_name': 'MAHLE', 'synonyms': []}
        )

        # Product groups
        autoparts, _ = ProductGroup.objects.get_or_create(name='Автозапчасти', parent=None)
        filters, _ = ProductGroup.objects.get_or_create(name='Фильтры', parent=autoparts)
        oil_filters, _ = ProductGroup.objects.get_or_create(name='Фильтры масляные', parent=filters)
        air_filters, _ = ProductGroup.objects.get_or_create(name='Фильтры воздушные', parent=filters)

        # Products
        oc90, _ = Product.objects.get_or_create(
            clean_article='OC90', brand=mann,
            defaults={
                'original_article': 'OC-90',
                'product_group': oil_filters,
                'barcode': '4011558726409',
                'name_short': 'Фильтр масляный',
                'name_full': 'Фильтр масляный MANN OC90 для VW/Audi 1.6-2.0 TDI',
                'hs_code': '8421230000',
                'country_of_origin': 'DE',
                'weight_net_kg': Decimal('0.280'),
            }
        )
        bosch_filter, _ = Product.objects.get_or_create(
            clean_article='1987302803', brand=bosch,
            defaults={
                'original_article': '1 987 302 803',
                'product_group': air_filters,
                'name_short': 'Фильтр воздушный BOSCH',
                'country_of_origin': 'DE',
            }
        )

        # Client groups
        retail, _ = ClientGroup.objects.get_or_create(code='RETAIL', defaults={'name': 'Розница'})
        small_wh, _ = ClientGroup.objects.get_or_create(code='SMALL_WH', defaults={'name': 'Мелкий опт'})
        large_wh, _ = ClientGroup.objects.get_or_create(code='LARGE_WH', defaults={'name': 'Крупный опт'})
        vip, _ = ClientGroup.objects.get_or_create(code='VIP_EXPORT', defaults={'name': 'VIP / Экспорт'})

        # Clients
        retail_client, _ = Client.objects.get_or_create(
            name='Иван Петров', defaults={
                'client_group': retail, 'currency': rub,
                'credit_limit': Decimal('0'),
            }
        )
        wh_client, _ = Client.objects.get_or_create(
            name='Speed Auto Parts LLC', defaults={
                'client_group': large_wh, 'currency': usd,
                'credit_limit': Decimal('50000.00'),
            }
        )

        # Suppliers
        supplier_de, _ = Supplier.objects.get_or_create(
            name='AutoParts Global (DE)', defaults={
                'email': 'orders@autoparts-global.com',
                'currency': eur,
                'delivery_days_min': 5, 'delivery_days_max': 7,
                'confirmation_rate': Decimal('0.950'),
                'on_time_delivery': Decimal('0.880'),
                'defect_rate': Decimal('0.020'),
            }
        )
        supplier_ru, _ = Supplier.objects.get_or_create(
            name='АвтоТрейд Москва', defaults={
                'currency': rub,
                'delivery_days_min': 1, 'delivery_days_max': 2,
                'confirmation_rate': Decimal('0.920'),
                'on_time_delivery': Decimal('0.950'),
                'defect_rate': Decimal('0.015'),
            }
        )

        # Supplier offers
        SupplierPrice.objects.update_or_create(
            supplier=supplier_de, product=oc90,
            defaults={'price': Decimal('3.20'), 'quantity': 500},
        )
        SupplierPrice.objects.update_or_create(
            supplier=supplier_ru, product=oc90,
            defaults={'price': Decimal('340.00'), 'quantity': 120},
        )
        SupplierPrice.objects.update_or_create(
            supplier=supplier_de, product=bosch_filter,
            defaults={'price': Decimal('11.80'), 'quantity': 200},
        )

        # Rounding strategies
        psych99, _ = RoundingStrategy.objects.get_or_create(
            code='psych99', defaults={'name': 'Психологическое .99',
                                      'algorithm': 'psychological_99'}
        )
        math_round, _ = RoundingStrategy.objects.get_or_create(
            code='math', defaults={'name': 'Математическое до целого',
                                   'algorithm': 'math'}
        )

        # --- Pricing rules ---
        # Matrix rule (lowest priority = matches last)
        matrix_retail, _ = PricingRule.objects.get_or_create(
            name='Матрица — Розница',
            defaults={
                'priority': 100, 'level': 'matrix',
                'client_group': retail,
                'rounding': psych99,
                'floor_margin_percent': Decimal('10'),
                'ceiling_markup_percent': Decimal('80'),
                'is_active': True,
            }
        )
        matrix_rows = [
            (Decimal('0.01'), Decimal('5.00'), Decimal('50')),
            (Decimal('5.01'), Decimal('20.00'), Decimal('40')),
            (Decimal('20.01'), Decimal('100.00'), Decimal('30')),
            (Decimal('100.01'), Decimal('500.00'), Decimal('22')),
            (Decimal('500.01'), Decimal('99999999'), Decimal('15')),
        ]
        for f, t, m in matrix_rows:
            PriceRangeMatrix.objects.get_or_create(
                rule=matrix_retail, price_from=f, price_to=t,
                defaults={'markup_percent': m},
            )

        matrix_wh, _ = PricingRule.objects.get_or_create(
            name='Матрица — Крупный опт',
            defaults={
                'priority': 100, 'level': 'matrix',
                'client_group': large_wh,
                'rounding': math_round,
                'floor_margin_percent': Decimal('8'),
                'ceiling_markup_percent': Decimal('60'),
                'is_active': True,
            }
        )
        for f, t, m in [
            (Decimal('0.01'), Decimal('5.00'), Decimal('30')),
            (Decimal('5.01'), Decimal('20.00'), Decimal('25')),
            (Decimal('20.01'), Decimal('100.00'), Decimal('18')),
            (Decimal('100.01'), Decimal('500.00'), Decimal('13')),
            (Decimal('500.01'), Decimal('99999999'), Decimal('9')),
        ]:
            PriceRangeMatrix.objects.get_or_create(
                rule=matrix_wh, price_from=f, price_to=t,
                defaults={'markup_percent': m},
            )

        # Brand-level rule: MANN +22% for wholesale (higher priority than matrix)
        mann_rule, _ = PricingRule.objects.get_or_create(
            name='MANN +22% для крупного опта',
            defaults={
                'priority': 50, 'level': 'brand',
                'brand': mann, 'client_group': large_wh,
                'markup_percent': Decimal('22'),
                'rounding': math_round,
                'floor_margin_percent': Decimal('8'),
                'ceiling_markup_percent': Decimal('50'),
                'is_active': True,
            }
        )
        RuleCoefficients.objects.get_or_create(
            rule=mann_rule,
            defaults={
                'delivery_coef': Decimal('1.020'),
                'reliability_coef': Decimal('1.000'),
                'currency_hedge': Decimal('1.010'),
            }
        )

        # Promo campaign example
        promo, _ = PromoCampaign.objects.get_or_create(
            name='Весенняя акция BOSCH -10%',
            defaults={
                'start_date': today - timedelta(days=1),
                'end_date': today + timedelta(days=30),
                'is_active': True,
            }
        )
        PromoItem.objects.get_or_create(
            campaign=promo, product=bosch_filter,
            defaults={'discount_percent': Decimal('10')}
        )

        # Contract price example — beats everything for that client
        ContractPrice.objects.get_or_create(
            client=wh_client, product=oc90, valid_from=today,
            defaults={
                'fixed_price': Decimal('4.00'),  # in client's currency (USD)
                'valid_to': today + timedelta(days=365),
                'contract_ref': 'CT-2026-001',
                'is_active': True,
            }
        )

        # --- Demo orders ---
        from apps.orders.models import Order, OrderItem, OrderStatusLog
        from apps.orders.router import generate_order_number
        from apps.pricing.engine import PricingEngine

        if not Order.objects.exists():
            engine = PricingEngine()

            # Order 1: retail, OC90 × 5 (matrix rule)
            best_offer = SupplierPrice.objects.filter(product=oc90).order_by('price').first()
            if best_offer:
                price = engine.calculate(oc90, retail_client, best_offer)
                o1 = Order.objects.create(
                    order_number=generate_order_number(),
                    client=retail_client, status='new',
                    currency=retail_client.currency.code,
                    notes='Демо-заказ розницы',
                )
                OrderItem.objects.create(
                    order=o1, product=oc90, quantity=Decimal('5'),
                    unit_price=price.final_price,
                    price_breakdown=price.to_dict(),
                )
                o1.recalculate_total()
                OrderStatusLog.objects.create(order=o1, from_status='', to_status='new', comment='Seed')

            # Order 2: wholesale (Speed) - uses contract price
            best_offer = SupplierPrice.objects.filter(product=oc90).order_by('price').first()
            if best_offer:
                price = engine.calculate(oc90, wh_client, best_offer)
                o2 = Order.objects.create(
                    order_number=generate_order_number(),
                    client=wh_client, status='new',
                    currency=wh_client.currency.code,
                    notes='Демо-заказ опт (контрактная цена)',
                )
                OrderItem.objects.create(
                    order=o2, product=oc90, quantity=Decimal('50'),
                    unit_price=price.final_price,
                    price_breakdown=price.to_dict(),
                )
                o2.recalculate_total()
                OrderStatusLog.objects.create(order=o2, from_status='', to_status='new', comment='Seed')

        self.stdout.write(self.style.SUCCESS('✓ Demo data seeded.'))
        self.stdout.write('Try:')
        self.stdout.write(f'  curl "http://localhost:8000/api/v1/products/search/?article=OC90&client_id={retail_client.id}"')
        self.stdout.write(f'  curl "http://localhost:8000/api/v1/products/search/?article=OC90&client_id={wh_client.id}"  # uses contract price')
        self.stdout.write(f'  curl "http://localhost:8000/api/v1/products/search/?article=1987302803&client_id={retail_client.id}"  # has promo')
        self.stdout.write(f'  curl "http://localhost:8000/api/v1/dashboard/"')
        self.stdout.write(f'  curl "http://localhost:8000/api/v1/orders/"')
