"""
Standalone smoke test for the Smart Pricing Engine.

Replicates the exact arithmetic of apps/pricing/engine.py but replaces
Django ORM lookups with in-memory dataclasses. No Django, no DB.

Run: python3 smoke_test_engine.py
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP
from typing import Optional

TWO_PLACES = Decimal('0.01')


# ------------------------------------------------------------ in-memory models

@dataclass
class Currency:
    code: str


@dataclass
class ExchangeRate:
    currency_code: str
    rate: Decimal          # to RUB
    coefficient: Decimal   # hedge multiplier

    @property
    def effective_rate(self) -> Decimal:
        return self.rate * self.coefficient


@dataclass
class Brand:
    id: int
    name: str


@dataclass
class ProductGroup:
    id: int
    name: str


@dataclass
class Product:
    id: int
    article: str
    brand: Brand
    product_group: ProductGroup


@dataclass
class Supplier:
    id: int
    name: str
    currency: Currency


@dataclass
class SupplierPrice:
    supplier: Supplier
    product: Product
    price: Decimal
    quantity: int


@dataclass
class ClientGroup:
    id: int
    code: str


@dataclass
class Client:
    id: int
    name: str
    client_group: ClientGroup
    currency: Currency


@dataclass
class RoundingStrategy:
    code: str
    name: str
    algorithm: str


@dataclass
class RuleCoefficients:
    delivery_coef: Decimal = Decimal('1.000')
    reliability_coef: Decimal = Decimal('1.000')
    currency_hedge: Decimal = Decimal('1.000')


@dataclass
class MatrixRow:
    price_from: Decimal
    price_to: Decimal
    markup_percent: Decimal


@dataclass
class PricingRule:
    id: int
    name: str
    priority: int
    level: str
    product: Optional[Product] = None
    brand: Optional[Brand] = None
    product_group: Optional[ProductGroup] = None
    client_group: Optional[ClientGroup] = None
    markup_percent: Optional[Decimal] = None
    fixed_price: Optional[Decimal] = None
    floor_margin_percent: Decimal = Decimal('5.00')
    ceiling_markup_percent: Decimal = Decimal('100.00')
    rounding: Optional[RoundingStrategy] = None
    matrix_rows: list = field(default_factory=list)
    coefficients: Optional[RuleCoefficients] = None
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    is_active: bool = True
    created_at: date = field(default_factory=date.today)


@dataclass
class ContractPrice:
    client: Client
    product: Product
    fixed_price: Decimal
    valid_from: date
    valid_to: date
    contract_ref: str = ''
    is_active: bool = True


@dataclass
class ClientDiscount:
    client: Client
    percent: Decimal
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    is_active: bool = True


@dataclass
class PromoCampaign:
    name: str
    start_date: date
    end_date: date
    is_active: bool = True


@dataclass
class PromoItem:
    campaign: PromoCampaign
    product: Product
    discount_percent: Decimal


# ---------------------------------------------------- in-memory "database"

class DB:
    exchange_rates: list[ExchangeRate] = []
    rules: list[PricingRule] = []
    contracts: list[ContractPrice] = []
    client_discounts: list[ClientDiscount] = []
    promo_items: list[PromoItem] = []


# ----------------------------------------------------- engine (same as Django)

@dataclass
class PriceStep:
    name: str
    value: Decimal
    note: str = ''


@dataclass
class PriceResult:
    final_price: Decimal
    currency: str
    breakdown: list = field(default_factory=list)
    rule_applied: Optional[str] = None
    source: str = 'calculated'


class PricingEngine:
    def __init__(self):
        self.today = date.today()

    def calculate(self, product: Product, client: Client,
                  supplier_offer: SupplierPrice) -> PriceResult:
        client_currency = client.currency.code
        steps: list[PriceStep] = []

        # Step 1: Contract
        contract = self._find_contract(product, client)
        if contract is not None:
            steps.append(PriceStep('contract_price', contract.fixed_price,
                                   f'Contract {contract.contract_ref}'))
            return PriceResult(
                final_price=contract.fixed_price.quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
                currency=client_currency,
                breakdown=steps,
                rule_applied=f'contract:{contract.contract_ref}',
                source='contract',
            )

        purchase_price = self._to_client_currency(
            supplier_offer.price, supplier_offer.supplier.currency, client.currency
        )
        steps.append(PriceStep('purchase_price', purchase_price,
                               f'{supplier_offer.price} {supplier_offer.supplier.currency.code} → {client_currency}'))

        # Step 2: Find rule
        rule = self._find_rule(product, client)

        # Step 3: Base markup
        if rule is not None and rule.fixed_price is not None:
            base_price = rule.fixed_price
            steps.append(PriceStep('fixed_price_rule', base_price, f'Rule #{rule.id}'))
        else:
            markup_percent = self._resolve_markup(rule, purchase_price)
            base_price = purchase_price * (Decimal('1') + markup_percent / Decimal('100'))
            steps.append(PriceStep('after_markup', base_price, f'+{markup_percent}%'))

        # Step 4: Coefficients
        if rule is not None and rule.coefficients is not None:
            c = rule.coefficients
            combined = c.delivery_coef * c.reliability_coef * c.currency_hedge
            base_price = base_price * combined
            steps.append(PriceStep('after_coefficients', base_price, f'× {combined:.4f}'))

        # Step 5: Client discount
        discount = self._find_client_discount(client)
        if discount is not None:
            base_price = base_price * (Decimal('1') - discount.percent / Decimal('100'))
            steps.append(PriceStep('after_client_discount', base_price,
                                   f'-{discount.percent}%'))

        # Step 6: Promo
        promo_pct = self._find_promo_discount(product)
        if promo_pct is not None:
            base_price = base_price * (Decimal('1') - promo_pct / Decimal('100'))
            steps.append(PriceStep('after_promo', base_price, f'-{promo_pct}% promo'))

        # Step 7: Round
        rounded = self._apply_rounding(base_price, rule)
        if rounded != base_price:
            steps.append(PriceStep('after_rounding', rounded,
                                   rule.rounding.name if (rule and rule.rounding) else ''))
        base_price = rounded

        # Step 8: Clamp
        clamped = self._apply_clamp(base_price, purchase_price, rule)
        if clamped != base_price:
            steps.append(PriceStep('after_clamp', clamped, 'floor/ceiling enforced'))

        final_price = clamped.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        return PriceResult(
            final_price=final_price,
            currency=client_currency,
            breakdown=steps,
            rule_applied=(f'rule:{rule.id}' if rule else 'fallback'),
            source='calculated' if rule else 'fallback',
        )

    # ---------------- internals

    def _find_contract(self, product, client):
        for c in DB.contracts:
            if (c.is_active and c.client is client and c.product is product
                    and c.valid_from <= self.today <= c.valid_to):
                return c
        return None

    def _find_client_discount(self, client):
        matches = [d for d in DB.client_discounts
                   if d.is_active and d.client is client
                   and (d.valid_from is None or d.valid_from <= self.today)
                   and (d.valid_to is None or self.today <= d.valid_to)]
        return max(matches, key=lambda d: d.percent) if matches else None

    def _find_promo_discount(self, product):
        matches = [p for p in DB.promo_items
                   if p.campaign.is_active
                   and p.product is product
                   and p.campaign.start_date <= self.today <= p.campaign.end_date]
        return max(matches, key=lambda p: p.discount_percent).discount_percent if matches else None

    def _find_rule(self, product: Product, client: Client):
        """Exact same hierarchy logic as Django version, but in Python."""
        candidates = []
        for r in DB.rules:
            if not r.is_active:
                continue
            if r.valid_from and r.valid_from > self.today:
                continue
            if r.valid_to and r.valid_to < self.today:
                continue
            if r.client_group and r.client_group is not client.client_group:
                continue
            if r.product and r.product is not product:
                continue
            if r.brand and r.brand is not product.brand:
                continue
            if r.product_group and r.product_group is not product.product_group:
                continue
            candidates.append(r)
        # sort: priority asc, created_at desc (newer wins tiebreak)
        candidates.sort(key=lambda r: (r.priority, -r.created_at.toordinal()))
        return candidates[0] if candidates else None

    def _resolve_markup(self, rule, purchase_price):
        DEFAULT = Decimal('30')
        if rule is None:
            return DEFAULT
        if rule.markup_percent is not None:
            return rule.markup_percent
        if rule.level == 'matrix':
            for row in rule.matrix_rows:
                if row.price_from <= purchase_price < row.price_to:
                    return row.markup_percent
        return DEFAULT

    def _apply_rounding(self, price, rule):
        strategy = rule.rounding if rule else None
        if strategy is None or strategy.algorithm == 'none':
            return price.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        algo = strategy.algorithm
        if algo == 'math':
            return price.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
        if algo == 'up':
            return price.quantize(Decimal('1'), rounding=ROUND_UP)
        if algo == 'tens':
            return (price / Decimal('10')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * Decimal('10')
        if algo == 'psychological_99':
            return price.quantize(Decimal('1'), rounding=ROUND_HALF_UP) - Decimal('0.01')
        if algo == 'psychological_95':
            return price.quantize(Decimal('1'), rounding=ROUND_HALF_UP) - Decimal('0.05')
        if algo == 'psychological_90':
            return price.quantize(Decimal('1'), rounding=ROUND_HALF_UP) - Decimal('0.10')
        return price

    def _apply_clamp(self, price, purchase_price, rule):
        if rule is None:
            return price
        floor = purchase_price * (Decimal('1') + rule.floor_margin_percent / Decimal('100'))
        ceiling = purchase_price * (Decimal('1') + rule.ceiling_markup_percent / Decimal('100'))
        if price < floor:
            return floor
        if price > ceiling:
            return ceiling
        return price

    def _to_client_currency(self, amount, from_cur, to_cur):
        if from_cur.code == to_cur.code:
            return amount

        def latest(code):
            if code == 'RUB':
                return Decimal('1')
            for er in DB.exchange_rates:
                if er.currency_code == code:
                    return er.effective_rate
            raise ValueError(f'No rate for {code}')

        amount_rub = amount * latest(from_cur.code)
        return amount_rub / latest(to_cur.code)


# ------------------------------------------------------------------- fixtures

def seed():
    today = date.today()

    rub = Currency('RUB')
    usd = Currency('USD')
    eur = Currency('EUR')

    DB.exchange_rates = [
        ExchangeRate('USD', Decimal('95.00'), Decimal('1.02')),
        ExchangeRate('EUR', Decimal('102.00'), Decimal('1.02')),
    ]

    mann = Brand(1, 'MANN-FILTER')
    bosch = Brand(2, 'BOSCH')

    oil_filters = ProductGroup(1, 'Фильтры масляные')
    air_filters = ProductGroup(2, 'Фильтры воздушные')

    oc90 = Product(1, 'OC90', mann, oil_filters)
    bosch_filter = Product(2, '1987302803', bosch, air_filters)

    retail = ClientGroup(1, 'RETAIL')
    large_wh = ClientGroup(2, 'LARGE_WH')

    ivan = Client(1, 'Иван Петров', retail, rub)
    speed = Client(2, 'Speed Auto Parts LLC', large_wh, usd)

    supplier_de = Supplier(1, 'AutoParts Global (DE)', eur)

    oc90_offer = SupplierPrice(supplier_de, oc90, Decimal('3.20'), 500)
    bosch_offer = SupplierPrice(supplier_de, bosch_filter, Decimal('11.80'), 200)

    psych99 = RoundingStrategy('psych99', 'Психологическое .99', 'psychological_99')
    math_round = RoundingStrategy('math', 'Математическое до целого', 'math')

    # Matrix for retail
    matrix_retail = PricingRule(
        id=1, name='Матрица — Розница', priority=100, level='matrix',
        client_group=retail, rounding=psych99,
        floor_margin_percent=Decimal('10'), ceiling_markup_percent=Decimal('80'),
        matrix_rows=[
            MatrixRow(Decimal('0.01'), Decimal('5.00'), Decimal('50')),
            MatrixRow(Decimal('5.01'), Decimal('20.00'), Decimal('40')),
            MatrixRow(Decimal('20.01'), Decimal('100.00'), Decimal('30')),
            MatrixRow(Decimal('100.01'), Decimal('500.00'), Decimal('22')),
            MatrixRow(Decimal('500.01'), Decimal('99999999'), Decimal('15')),
        ],
    )

    # MANN-specific rule for wholesale
    mann_rule = PricingRule(
        id=2, name='MANN +22% для крупного опта', priority=50, level='brand',
        brand=mann, client_group=large_wh, markup_percent=Decimal('22'),
        rounding=math_round,
        floor_margin_percent=Decimal('8'), ceiling_markup_percent=Decimal('50'),
        coefficients=RuleCoefficients(
            delivery_coef=Decimal('1.020'),
            reliability_coef=Decimal('1.000'),
            currency_hedge=Decimal('1.010'),
        ),
    )

    DB.rules = [matrix_retail, mann_rule]

    DB.promo_items = [
        PromoItem(
            campaign=PromoCampaign(
                'Весенняя акция BOSCH',
                start_date=today - timedelta(days=1),
                end_date=today + timedelta(days=30),
            ),
            product=bosch_filter,
            discount_percent=Decimal('10'),
        )
    ]

    DB.contracts = [
        ContractPrice(
            client=speed, product=oc90, fixed_price=Decimal('4.00'),
            valid_from=today, valid_to=today + timedelta(days=365),
            contract_ref='CT-2026-001',
        )
    ]

    return {
        'oc90': oc90, 'oc90_offer': oc90_offer,
        'bosch_filter': bosch_filter, 'bosch_offer': bosch_offer,
        'ivan': ivan, 'speed': speed,
    }


# -------------------------------------------------------------------- runner

def print_result(title: str, result: PriceResult):
    bar = '─' * 66
    print(f'\n{bar}')
    print(f'  {title}')
    print(bar)
    print(f'  Final price:   {result.final_price} {result.currency}')
    print(f'  Source:        {result.source}')
    print(f'  Rule applied:  {result.rule_applied}')
    print(f'\n  Breakdown (step by step):')
    for i, step in enumerate(result.breakdown, 1):
        note = f'  ← {step.note}' if step.note else ''
        print(f'    {i}. {step.name:<22} {step.value:>14.6f}{note}')


def main():
    data = seed()
    engine = PricingEngine()

    # Scenario 1: retail buyer, OC90 via matrix rule, psychological rounding
    r1 = engine.calculate(data['oc90'], data['ivan'], data['oc90_offer'])
    print_result('Сценарий 1: розница (Иван), OC90 → матричное правило + .99', r1)

    # Scenario 2: wholesale buyer with active contract — shortcut path
    r2 = engine.calculate(data['oc90'], data['speed'], data['oc90_offer'])
    print_result('Сценарий 2: опт (Speed), OC90 → КОНТРАКТНАЯ цена (обход всех правил)', r2)

    # Scenario 3: retail, Bosch filter — matrix + active promo
    r3 = engine.calculate(data['bosch_filter'], data['ivan'], data['bosch_offer'])
    print_result('Сценарий 3: розница (Иван), BOSCH → матрица + промо -10%', r3)

    # Quick sanity assertions
    assert r1.source == 'calculated' and r1.rule_applied == 'rule:1'
    assert r2.source == 'contract' and r2.final_price == Decimal('4.00')
    assert r3.source == 'calculated' and r3.rule_applied == 'rule:1'
    # promo should reduce the price vs. scenario 1 arithmetic
    # purchase_rub(3.20 EUR) ≈ 332.928 — in matrix bracket 100-500 → +22%
    print('\n✓ All assertions passed.\n')


if __name__ == '__main__':
    main()
