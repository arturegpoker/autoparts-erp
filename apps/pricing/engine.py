"""
Smart Pricing Engine — the heart of the system.

Calculates price for (product, client, supplier_offer) by walking the rule hierarchy,
applying coefficients, rounding, and clamping to floor/ceiling bounds.

Every step is recorded in PriceBreakdown for full transparency.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, asdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP
from typing import Optional

from django.core.cache import cache
from django.db.models import Q

logger = logging.getLogger(__name__)

TWO_PLACES = Decimal('0.01')


@dataclass
class PriceStep:
    """One step in the breakdown trail."""
    name: str
    value: Decimal
    note: str = ''


@dataclass
class PriceResult:
    final_price: Decimal
    currency: str
    breakdown: list = field(default_factory=list)
    rule_applied: Optional[str] = None
    source: str = 'calculated'  # 'calculated' | 'cache' | 'contract' | 'fallback'

    def to_dict(self) -> dict:
        return {
            'final_price': str(self.final_price),
            'currency': self.currency,
            'source': self.source,
            'rule_applied': self.rule_applied,
            'breakdown': [
                {'name': s.name, 'value': str(s.value), 'note': s.note}
                for s in self.breakdown
            ],
        }


class PricingEngine:
    """
    9-step pricing pipeline:
      1. Check contract prices (highest precedence, shortcut)
      2. Find applicable rule by hierarchy
      3. Determine base markup (fixed price / markup % / matrix row)
      4. Apply coefficients (delivery, reliability, currency hedge)
      5. Apply client-level discount
      6. Apply active promo discount
      7. Round per strategy
      8. Clamp to floor/ceiling
      9. Persist to cache + history
    """

    def __init__(self):
        self.today = date.today()

    # ------------------------------------------------------------------ public

    def calculate(self, product, client, supplier_offer) -> PriceResult:
        """
        Main entry point.
        supplier_offer: SupplierPrice instance (with supplier, currency access)
        """
        from apps.masterdata.models import SupplierPrice

        if not isinstance(supplier_offer, SupplierPrice):
            raise TypeError('supplier_offer must be a SupplierPrice instance')

        client_currency = client.currency.code
        steps: list[PriceStep] = []

        # Step 1: Contract price
        contract = self._find_contract_price(product, client)
        if contract is not None:
            steps.append(PriceStep('contract_price', contract.fixed_price,
                                   f'Contract {contract.contract_ref or contract.id}'))
            return PriceResult(
                final_price=contract.fixed_price.quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
                currency=client_currency,
                breakdown=steps,
                rule_applied=f'contract:{contract.id}',
                source='contract',
            )

        purchase_price = self._to_client_currency(
            supplier_offer.price, supplier_offer.supplier.currency, client.currency
        )
        steps.append(PriceStep('purchase_price', purchase_price,
                               f'{supplier_offer.price} {supplier_offer.supplier.currency} → {client_currency}'))

        # Step 2: Find matching rule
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
        if rule is not None:
            try:
                coefs = rule.coefficients
                combined = coefs.delivery_coef * coefs.reliability_coef * coefs.currency_hedge
                base_price = base_price * combined
                steps.append(PriceStep('after_coefficients', base_price,
                                       f'× {combined:.4f}'))
            except Exception:
                pass  # no coefficients attached

        # Step 5: Client discount
        discount = self._find_client_discount(client)
        if discount is not None:
            base_price = base_price * (Decimal('1') - discount.percent / Decimal('100'))
            steps.append(PriceStep('after_client_discount', base_price, f'-{discount.percent}%'))

        # Step 6: Promo
        promo_pct = self._find_promo_discount(product)
        if promo_pct is not None:
            base_price = base_price * (Decimal('1') - promo_pct / Decimal('100'))
            steps.append(PriceStep('after_promo', base_price, f'-{promo_pct}% promo'))

        # Step 7: Round
        rounded = self._apply_rounding(base_price, rule)
        if rounded != base_price:
            steps.append(PriceStep('after_rounding', rounded, self._rounding_note(rule)))
        base_price = rounded

        # Step 8: Clamp floor/ceiling (hard limits take precedence over everything)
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

    # ------------------------------------------------------------- internals

    def _find_contract_price(self, product, client):
        from .models import ContractPrice
        return (ContractPrice.objects
                .filter(product=product, client=client, is_active=True,
                        valid_from__lte=self.today, valid_to__gte=self.today)
                .first())

    def _find_client_discount(self, client):
        from .models import ClientDiscount
        return (ClientDiscount.objects
                .filter(client=client, is_active=True)
                .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=self.today))
                .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=self.today))
                .order_by('-percent').first())

    def _find_promo_discount(self, product) -> Optional[Decimal]:
        from .models import PromoItem
        item = (PromoItem.objects
                .select_related('campaign')
                .filter(product=product, campaign__is_active=True,
                        campaign__start_date__lte=self.today,
                        campaign__end_date__gte=self.today)
                .order_by('-discount_percent').first())
        return item.discount_percent if item else None

    def _find_rule(self, product, client):
        """
        Walk the hierarchy from most specific to most generic.
        Returns the first matching active rule by priority, then created_at.
        """
        from .models import PricingRule
        client_group = client.client_group

        # Build filter: rule applies if each non-null target matches our context,
        # and the rule's own targeting aligns with its declared level.
        candidates = (PricingRule.objects
                      .select_related('coefficients', 'rounding')
                      .prefetch_related('matrix_rows')
                      .filter(is_active=True)
                      .filter(Q(valid_from__isnull=True) | Q(valid_from__lte=self.today))
                      .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=self.today))
                      .filter(Q(client_group__isnull=True) | Q(client_group=client_group))
                      .filter(Q(product__isnull=True) | Q(product=product))
                      .filter(Q(brand__isnull=True) | Q(brand=product.brand))
                      .filter(Q(product_group__isnull=True) | Q(product_group=product.product_group))
                      .order_by('priority', '-created_at'))

        return candidates.first()

    def _resolve_markup(self, rule, purchase_price: Decimal) -> Decimal:
        """Return markup % to apply. Handles matrix rules and fallback."""
        from django.conf import settings

        if rule is None:
            return Decimal(str(settings.PRICING_DEFAULT_MARKUP))

        if rule.markup_percent is not None:
            return rule.markup_percent

        # matrix level: find the range row that contains the purchase price
        if rule.level == 'matrix':
            row = rule.matrix_rows.filter(
                price_from__lte=purchase_price, price_to__gt=purchase_price
            ).first()
            if row:
                return row.markup_percent

        return Decimal(str(settings.PRICING_DEFAULT_MARKUP))

    def _apply_rounding(self, price: Decimal, rule) -> Decimal:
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

    def _rounding_note(self, rule) -> str:
        return rule.rounding.name if (rule and rule.rounding) else ''

    def _apply_clamp(self, price: Decimal, purchase_price: Decimal, rule) -> Decimal:
        """Floor = purchase × (1 + floor_margin%); Ceiling = purchase × (1 + ceiling_markup%)."""
        if rule is None:
            return price
        floor = purchase_price * (Decimal('1') + rule.floor_margin_percent / Decimal('100'))
        ceiling = purchase_price * (Decimal('1') + rule.ceiling_markup_percent / Decimal('100'))
        if price < floor:
            return floor
        if price > ceiling:
            return ceiling
        return price

    def _to_client_currency(self, amount: Decimal, from_currency, to_currency) -> Decimal:
        """
        Convert via RUB as pivot using latest effective exchange rates.
        If both currencies are the same, return as-is.
        """
        if from_currency.code == to_currency.code:
            return amount

        from apps.masterdata.models import ExchangeRate

        def latest_rate(code):
            if code == 'RUB':
                return Decimal('1')
            er = ExchangeRate.objects.filter(currency_id=code).order_by('-rate_date').first()
            if er is None:
                raise ValueError(f'No exchange rate found for {code}')
            return er.effective_rate

        amount_rub = amount * latest_rate(from_currency.code)
        return amount_rub / latest_rate(to_currency.code)

    # ---------------------------------------------- pre-calculation (bulk)

    def precalculate_for_product(self, product):
        """
        Recompute cache for a product × each client group.
        Called from Celery after price list upload or rule change.
        """
        from apps.masterdata.models import ClientGroup, SupplierPrice, Client
        from .models import PriceCache

        best = (SupplierPrice.objects
                .filter(product=product, quantity__gt=0)
                .order_by('price').first())
        if best is None:
            return 0

        count = 0
        for group in ClientGroup.objects.all():
            # use a representative client from this group (or skip if empty)
            client = Client.objects.filter(client_group=group).first()
            if client is None:
                continue
            result = self.calculate(product=product, client=client, supplier_offer=best)
            PriceCache.objects.update_or_create(
                product=product, client_group=group,
                defaults={
                    'final_price': result.final_price,
                    'breakdown': result.to_dict(),
                },
            )
            # mirror to Redis
            cache.set(
                f'price:{product.id}:{group.id}',
                str(result.final_price),
                timeout=3600,
            )
            count += 1
        return count
