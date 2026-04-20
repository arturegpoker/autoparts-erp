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
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP, InvalidOperation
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

    def calculate(self, product, client, supplier_offer, use_cache: bool = True) -> PriceResult:
        """
        Main entry point.
        supplier_offer: SupplierPrice instance (with supplier, currency access)
        use_cache: if True, try Redis first
        """
        from apps.masterdata.models import SupplierPrice

        if not isinstance(supplier_offer, SupplierPrice):
            raise TypeError('supplier_offer must be a SupplierPrice instance')

        client_currency = client.currency.code
        steps: list[PriceStep] = []

        # Step 0: try cache
        cache_key = f'price:{product.id}:{client.client_group_id}:{supplier_offer.id}'
        if use_cache:
            cached = cache.get(cache_key)
            if cached is not None:
                try:
                    price_value = Decimal(cached)
                    steps.append(PriceStep('cache_hit', price_value, cache_key))
                    return PriceResult(
                        final_price=price_value,
                        currency=client_currency,
                        breakdown=steps,
                        rule_applied='cache',
                        source='cache',
                    )
                except (InvalidOperation, TypeError):
                    pass  # bad cached value, recompute

        # Step 1: Contract price
        contract = self._find_contract_price(product, client)
        if contract is not None:
            steps.append(PriceStep('contract_price', contract.fixed_price,
                                   f'Contract {contract.contract_ref or contract.id}'))
            final = contract.fixed_price.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            if use_cache:
                cache.set(cache_key, str(final), timeout=self._cache_ttl())
            return PriceResult(
                final_price=final,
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

        # Step 9: persist to Redis cache
        if use_cache:
            try:
                cache.set(cache_key, str(final_price), timeout=self._cache_ttl())
            except Exception as e:
                logger.warning('Failed to write cache: %s', e)

        # Step 10: log to PriceHistory if price changed since last record
        self._log_price_change(product, client.client_group, final_price, rule,
                               reason='calculated')

        return PriceResult(
            final_price=final_price,
            currency=client_currency,
            breakdown=steps,
            rule_applied=(f'rule:{rule.id}' if rule else 'fallback'),
            source='calculated' if rule else 'fallback',
        )

    def _cache_ttl(self) -> int:
        """Cache TTL in seconds. Configurable via settings.PRICING_CACHE_TTL."""
        from django.conf import settings
        return getattr(settings, 'PRICING_CACHE_TTL', 3600)

    def _log_price_change(self, product, client_group, new_price, rule, reason: str) -> None:
        """
        Record a PriceHistory row only if price actually changed vs. last recorded.
        This avoids flooding the table when nothing changes.
        """
        from .models import PriceHistory
        try:
            last = (PriceHistory.objects
                    .filter(product=product, client_group=client_group)
                    .order_by('-changed_at').first())
            if last is not None and last.new_price == new_price:
                return  # no change
            PriceHistory.objects.create(
                product=product,
                client_group=client_group,
                old_price=last.new_price if last else None,
                new_price=new_price,
                reason=reason,
                triggered_by_rule=rule,
            )
        except Exception as e:
            # Never fail pricing because history logging failed
            logger.warning('Failed to log price change for %s: %s', product, e)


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

    # ---------------------------------------------- cache management

    @staticmethod
    def invalidate_product(product_id):
        """
        Remove all cached prices for this product, across all client groups
        and supplier offers. Call after a rule change or price update.
        """
        # Django cache doesn't support wildcard delete. Iterate known combos.
        from apps.masterdata.models import SupplierPrice, ClientGroup
        offer_ids = SupplierPrice.objects.filter(
            product_id=product_id,
        ).values_list('id', flat=True)
        group_ids = ClientGroup.objects.values_list('id', flat=True)
        for gid in group_ids:
            for oid in offer_ids:
                cache.delete(f'price:{product_id}:{gid}:{oid}')

    # ---------------------------------------------- pre-calculation (bulk)

    def precalculate_for_product(self, product):
        """
        Recompute cache for a product × each client group.
        Called from Celery after price list upload or rule change.

        IMPORTANT: for each client group we separately pick the cheapest offer
        converted to that client's currency. Simple sort-by-price across
        currencies is wrong (a 3.20 EUR offer is cheaper than 340 RUB).
        """
        from apps.masterdata.models import ClientGroup, SupplierPrice, Client
        from .models import PriceCache

        offers = list(
            SupplierPrice.objects
            .select_related('supplier', 'supplier__currency')
            .filter(product=product, quantity__gt=0, supplier__is_active=True)
        )
        if not offers:
            return 0

        count = 0
        for group in ClientGroup.objects.all():
            client = Client.objects.filter(client_group=group).first()
            if client is None:
                continue

            # Pick cheapest offer in THIS client's currency
            try:
                best = min(offers, key=lambda o: self._to_client_currency(
                    o.price, o.supplier.currency, client.currency,
                ))
            except Exception as e:
                logger.warning('FX conversion failed during precalc: %s', e)
                continue

            result = self.calculate(
                product=product, client=client, supplier_offer=best,
                use_cache=False,  # force recompute
            )
            PriceCache.objects.update_or_create(
                product=product, client_group=group,
                defaults={
                    'final_price': result.final_price,
                    'breakdown': result.to_dict(),
                },
            )
            count += 1
        return count
