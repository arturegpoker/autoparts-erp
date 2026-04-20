"""
Smart Order Router.

Given an Order with OrderItems, distributes each item across suppliers:
  1. For each item, find all SupplierPrices with matching product and quantity > 0
  2. Convert each offer's price to a common currency (client's) to compare fairly
  3. Sort offers by effective price ascending (cheapest first)
  4. Allocate greedily — take as much as available from cheapest, then next, etc.
  5. Group allocations by supplier → create PurchaseOrders
  6. Keep traceability: PurchaseOrderItem.order_item points back to OrderItem

Improvements over naive approach:
  - Multicurrency: compares USD offer vs RUB offer correctly via exchange rates
  - Atomic: single transaction; partial allocation is detected and reported
  - Idempotent: items already covered by existing PurchaseOrderItems are skipped
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from django.db import transaction
from django.utils.timezone import now

from apps.masterdata.models import SupplierPrice, Currency
from apps.pricing.engine import PricingEngine

from .models import Order, OrderItem, PurchaseOrder, PurchaseOrderItem, OrderStatusLog

logger = logging.getLogger(__name__)


@dataclass
class Allocation:
    order_item: OrderItem
    supplier_price: SupplierPrice
    quantity: Decimal
    unit_price: Decimal           # in supplier currency (for PurchaseOrder)
    unit_price_in_client_currency: Decimal  # normalized for comparison


@dataclass
class DistributionResult:
    purchase_orders: list = field(default_factory=list)
    distributed_items: int = 0
    total_items: int = 0
    shortages: list = field(default_factory=list)   # list of human-readable strings
    success: bool = True

    def to_dict(self) -> dict:
        return {
            'success': self.success,
            'purchase_orders': [
                {
                    'id': po.id,
                    'purchase_number': po.purchase_number,
                    'supplier': po.supplier.name,
                    'total_amount': str(po.total_amount),
                    'currency': po.currency,
                    'items_count': po.items.count(),
                }
                for po in self.purchase_orders
            ],
            'distributed_items': self.distributed_items,
            'total_items': self.total_items,
            'shortages': self.shortages,
        }


class OrderRouter:
    """Stateful router tied to a single order."""

    def __init__(self, order: Order):
        self.order = order
        self.engine = PricingEngine()

    def distribute(self, user=None) -> DistributionResult:
        """Main entry. Returns result with created POs and any shortages."""
        if self.order.status == 'cancelled':
            raise ValueError('Cannot distribute a cancelled order')

        # Idempotency: skip items already covered
        undistributed = [
            item for item in self.order.items.all()
            if not item.purchase_order_items.exists()
        ]
        result = DistributionResult(total_items=len(undistributed))

        if not undistributed:
            result.success = False
            result.shortages.append('All items already distributed')
            return result

        allocations: list[Allocation] = []

        for item in undistributed:
            item_allocs, shortage = self._allocate_item(item)
            allocations.extend(item_allocs)
            if shortage:
                result.shortages.append(shortage)

        if not allocations:
            result.success = False
            return result

        # Group allocations by supplier → create POs in one transaction
        with transaction.atomic():
            by_supplier: dict[int, list[Allocation]] = {}
            for alloc in allocations:
                sid = alloc.supplier_price.supplier_id
                by_supplier.setdefault(sid, []).append(alloc)

            for supplier_id, allocs in by_supplier.items():
                po = self._create_purchase_order(supplier_id, allocs)
                result.purchase_orders.append(po)

            # Transition order status: new → processing
            if self.order.status == 'new':
                OrderStatusLog.objects.create(
                    order=self.order,
                    from_status='new',
                    to_status='processing',
                    user=user,
                    comment=f'Распределено по {len(result.purchase_orders)} поставщикам',
                )
                self.order.status = 'processing'
                self.order.save(update_fields=['status', 'updated_at'])

        result.distributed_items = len(allocations)
        return result

    # ------------------------------------------------------------ internals

    def _allocate_item(self, item: OrderItem) -> tuple[list[Allocation], Optional[str]]:
        """
        Greedy allocation for a single OrderItem.
        Returns (allocations, shortage_message_or_None).
        """
        # Find all supplier offers for this exact product
        offers = list(
            SupplierPrice.objects
            .select_related('supplier', 'supplier__currency')
            .filter(product=item.product, quantity__gt=0, supplier__is_active=True)
        )

        if not offers:
            return [], f'{item.product} — нет поставщиков'

        client_currency = self.order.client.currency

        # Sort by effective price in client's currency
        def effective(offer: SupplierPrice) -> Decimal:
            try:
                return self.engine._to_client_currency(
                    offer.price, offer.supplier.currency, client_currency,
                )
            except Exception as e:
                logger.warning('FX lookup failed for %s: %s', offer, e)
                # offers we can't convert go last
                return Decimal('9' * 18)

        offers.sort(key=effective)

        allocations: list[Allocation] = []
        remaining = item.quantity
        for offer in offers:
            if remaining <= 0:
                break
            take = min(remaining, Decimal(offer.quantity))
            if take <= 0:
                continue
            allocations.append(Allocation(
                order_item=item,
                supplier_price=offer,
                quantity=take,
                unit_price=offer.price,
                unit_price_in_client_currency=effective(offer),
            ))
            remaining -= take

        shortage = None
        if remaining > 0:
            shortage = (
                f'{item.product} — не хватает {remaining} шт '
                f'(запрошено {item.quantity})'
            )
        return allocations, shortage

    def _create_purchase_order(self, supplier_id: int, allocs: list[Allocation]) -> PurchaseOrder:
        supplier = allocs[0].supplier_price.supplier
        purchase_number = _generate_purchase_number()
        total = sum(
            (a.quantity * a.unit_price for a in allocs),
            Decimal('0'),
        ).quantize(Decimal('0.01'))

        po = PurchaseOrder.objects.create(
            purchase_number=purchase_number,
            supplier_id=supplier_id,
            status='draft',
            total_amount=total,
            currency=supplier.currency.code,
            notes=f'Авто-распределение заказа {self.order.order_number}',
        )
        PurchaseOrderItem.objects.bulk_create([
            PurchaseOrderItem(
                purchase_order=po,
                product=a.supplier_price.product,
                order_item=a.order_item,
                quantity=a.quantity,
                unit_price=a.unit_price,
                total=(a.quantity * a.unit_price).quantize(Decimal('0.01')),
            )
            for a in allocs
        ])
        return po


def _generate_purchase_number() -> str:
    """Compact unique PO number: PO-YYMMDD-<6 hex>."""
    import secrets
    return f'PO-{now().strftime("%y%m%d")}-{secrets.token_hex(3).upper()}'


def generate_order_number() -> str:
    """Client order number: ORD-YYYYMMDD-<4 digits>."""
    import secrets
    return f'ORD-{now().strftime("%Y%m%d")}-{secrets.randbelow(10000):04d}'
