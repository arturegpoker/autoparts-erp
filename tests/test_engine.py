"""
Pricing engine tests.
Verifies: contract shortcut, matrix rule, floor clamp, cache hit, PriceHistory logging.
"""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.fixtures import domain  # noqa: F401


@pytest.mark.django_db
def test_retail_matrix_rule_applied(domain):
    """Retail buyer on OC90 from DE supplier → matrix rule 100-500 range → +22%."""
    from django.core.cache import cache
    from apps.pricing.engine import PricingEngine

    cache.clear()

    result = PricingEngine().calculate(
        product=domain['oc90'],
        client=domain['retail'],
        supplier_offer=domain['oc90_de'],
    )
    # purchase: 3.20 * 102 * 1.02 = 332.928 RUB → bracket 100-500 → +22% → 406.17
    # psych99 rounding → 405.99
    # floor = 332.928 * 1.10 = 366.22 — OK, 405.99 > 366.22
    assert result.source == 'calculated'
    assert result.rule_applied == f'rule:{domain["matrix_retail"].id}'
    assert result.currency == 'RUB'
    assert result.final_price == Decimal('405.99')


@pytest.mark.django_db
def test_contract_shortcut(domain):
    """Contract price bypasses all rules, coefficients, promos."""
    from apps.pricing.models import ContractPrice
    from apps.pricing.engine import PricingEngine

    today = date.today()
    ContractPrice.objects.create(
        client=domain['wholesale'], product=domain['oc90'],
        fixed_price=Decimal('4.00'),
        valid_from=today, valid_to=today + timedelta(days=365),
        contract_ref='CT-TEST', is_active=True,
    )

    result = PricingEngine().calculate(
        product=domain['oc90'],
        client=domain['wholesale'],
        supplier_offer=domain['oc90_de'],
    )
    assert result.source == 'contract'
    assert result.final_price == Decimal('4.00')
    assert result.currency == 'USD'
    assert len(result.breakdown) == 1  # only contract_price step


@pytest.mark.django_db
def test_floor_clamp_activates(domain):
    """
    Bosch air filter with promo -10% would go below floor.
    Floor should kick in and bring price back up.
    """
    from apps.pricing.models import PromoCampaign, PromoItem
    from apps.pricing.engine import PricingEngine

    today = date.today()
    camp = PromoCampaign.objects.create(
        name='BOSCH -10%',
        start_date=today - timedelta(days=1),
        end_date=today + timedelta(days=30),
        is_active=True,
    )
    PromoItem.objects.create(
        campaign=camp, product=domain['bosch_air'],
        discount_percent=Decimal('10'),
    )

    result = PricingEngine().calculate(
        product=domain['bosch_air'],
        client=domain['retail'],
        supplier_offer=domain['bosch_de'],
    )

    # purchase: 11.80 * 102 * 1.02 = 1227.672 RUB
    # bracket 500-∞ → +15% → 1411.82
    # promo -10% → 1270.64
    # psych99 rounding → 1270.99
    # floor = 1227.672 * 1.10 = 1350.44 — 1270.99 < 1350.44 → clamp triggers
    assert result.final_price == Decimal('1350.44')
    # breakdown should include the clamp step
    step_names = [s.name for s in result.breakdown]
    assert 'after_clamp' in step_names
    assert 'after_promo' in step_names


@pytest.mark.django_db
def test_cache_hit_on_second_call(domain):
    """Second calculate call should hit Redis cache."""
    from django.core.cache import cache
    from apps.pricing.engine import PricingEngine

    cache.clear()
    engine = PricingEngine()

    first = engine.calculate(
        domain['oc90'], domain['retail'], domain['oc90_de'],
    )
    assert first.source == 'calculated'

    second = engine.calculate(
        domain['oc90'], domain['retail'], domain['oc90_de'],
    )
    assert second.source == 'cache'
    assert second.final_price == first.final_price


@pytest.mark.django_db
def test_price_history_records_change(domain):
    """PriceHistory should log when final price changes."""
    from apps.pricing.models import PriceHistory
    from apps.pricing.engine import PricingEngine
    from django.core.cache import cache

    cache.clear()
    assert PriceHistory.objects.count() == 0

    PricingEngine().calculate(
        domain['oc90'], domain['retail'], domain['oc90_de'],
        use_cache=False,
    )
    # First call creates a history row
    assert PriceHistory.objects.filter(product=domain['oc90']).count() == 1

    # Second call with same inputs should NOT create duplicate
    PricingEngine().calculate(
        domain['oc90'], domain['retail'], domain['oc90_de'],
        use_cache=False,
    )
    assert PriceHistory.objects.filter(product=domain['oc90']).count() == 1
