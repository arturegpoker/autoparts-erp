"""
Tests for Smart Order Router.

Verifies: multicurrency-aware supplier selection, split across suppliers,
shortage detection, idempotency.
"""
from decimal import Decimal

import pytest

from tests.fixtures import domain  # noqa: F401


@pytest.mark.django_db
def test_router_picks_cheapest_in_client_currency(domain):
    """
    oc90 is available from DE (3.20 EUR) and RU (340 RUB).
    For RUB client: 3.20 EUR ≈ 332.93 RUB < 340 RUB, so DE wins.
    """
    from apps.orders.models import Order, OrderItem
    from apps.orders.router import OrderRouter, generate_order_number

    order = Order.objects.create(
        order_number=generate_order_number(),
        client=domain['retail'], currency='RUB',
    )
    OrderItem.objects.create(
        order=order, product=domain['oc90'],
        quantity=Decimal('10'), unit_price=Decimal('500'),
    )

    result = OrderRouter(order).distribute()
    assert result.success
    assert len(result.purchase_orders) == 1
    po = result.purchase_orders[0]
    assert po.supplier == domain['sup_de']
    assert po.currency == 'EUR'
    assert po.items.count() == 1
    assert po.items.first().quantity == Decimal('10')


@pytest.mark.django_db
def test_router_splits_across_suppliers_when_short(domain):
    """
    If the cheapest supplier can't cover the whole order,
    remainder goes to the next-cheapest.
    oc90_de has qty=500. We order 600 → split: 500 from DE, 100 from RU.
    """
    from apps.orders.models import Order, OrderItem
    from apps.orders.router import OrderRouter, generate_order_number

    order = Order.objects.create(
        order_number=generate_order_number(),
        client=domain['retail'], currency='RUB',
    )
    OrderItem.objects.create(
        order=order, product=domain['oc90'],
        quantity=Decimal('600'), unit_price=Decimal('500'),
    )

    result = OrderRouter(order).distribute()
    assert result.success
    # Two POs created, one per supplier
    assert len(result.purchase_orders) == 2
    totals_by_supplier = {po.supplier.name: po for po in result.purchase_orders}
    # DE gets 500 (its full stock), RU gets remaining 100
    de_po = totals_by_supplier[domain['sup_de'].name]
    ru_po = totals_by_supplier[domain['sup_ru'].name]
    assert de_po.items.first().quantity == Decimal('500')
    assert ru_po.items.first().quantity == Decimal('100')


@pytest.mark.django_db
def test_router_reports_shortage(domain):
    """Combined supplier stock is less than requested → shortage reported."""
    from apps.orders.models import Order, OrderItem
    from apps.orders.router import OrderRouter, generate_order_number

    # Total stock: 500 + 120 = 620. Request 1000.
    order = Order.objects.create(
        order_number=generate_order_number(),
        client=domain['retail'], currency='RUB',
    )
    OrderItem.objects.create(
        order=order, product=domain['oc90'],
        quantity=Decimal('1000'), unit_price=Decimal('500'),
    )
    result = OrderRouter(order).distribute()
    # Still partial-successful (allocations exist)
    assert result.success
    assert len(result.shortages) == 1
    assert '380' in result.shortages[0]  # 1000 - 620


@pytest.mark.django_db
def test_router_idempotent(domain):
    """Re-running distribute on an already-distributed order does nothing."""
    from apps.orders.models import Order, OrderItem
    from apps.orders.router import OrderRouter, generate_order_number

    order = Order.objects.create(
        order_number=generate_order_number(),
        client=domain['retail'], currency='RUB',
    )
    OrderItem.objects.create(
        order=order, product=domain['oc90'],
        quantity=Decimal('10'), unit_price=Decimal('500'),
    )

    r1 = OrderRouter(order).distribute()
    assert r1.success

    r2 = OrderRouter(order).distribute()
    assert not r2.success
    assert 'already distributed' in r2.shortages[0].lower()


@pytest.mark.django_db
def test_router_updates_order_status(domain):
    """Distribute transitions order from 'new' to 'processing' with log entry."""
    from apps.orders.models import Order, OrderItem, OrderStatusLog
    from apps.orders.router import OrderRouter, generate_order_number

    order = Order.objects.create(
        order_number=generate_order_number(),
        client=domain['retail'], currency='RUB',
    )
    OrderItem.objects.create(
        order=order, product=domain['oc90'],
        quantity=Decimal('10'), unit_price=Decimal('500'),
    )
    assert order.status == 'new'

    OrderRouter(order).distribute()

    order.refresh_from_db()
    assert order.status == 'processing'
    logs = OrderStatusLog.objects.filter(order=order)
    assert logs.count() == 1
    assert logs.first().to_status == 'processing'
