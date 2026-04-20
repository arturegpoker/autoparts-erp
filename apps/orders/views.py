from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.masterdata.models import Client, Product, SupplierPrice
from apps.pricing.engine import PricingEngine

from .models import Order, OrderItem, PurchaseOrder, OrderStatusLog
from .serializers import (
    OrderSerializer, OrderItemSerializer,
    PurchaseOrderSerializer, OrderStatusLogSerializer,
)
from .router import OrderRouter, generate_order_number


class OrderViewSet(viewsets.ModelViewSet):
    queryset = Order.objects.select_related('client', 'client__client_group').prefetch_related('items__product__brand').all()
    serializer_class = OrderSerializer
    filterset_fields = ['status', 'client']

    def create(self, request, *args, **kwargs):
        """
        Create an order with items in one call.
        Payload:
          {
            "client": 1,
            "items": [
              {"product": 1, "quantity": 10},
              {"product": 2, "quantity": 5}
            ]
          }
        Prices are calculated by PricingEngine for each item.
        """
        client_id = request.data.get('client')
        items_data = request.data.get('items') or []

        if not client_id or not items_data:
            return Response(
                {'error': 'client and non-empty items are required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        client = get_object_or_404(Client, pk=client_id)
        if client.is_blocked:
            return Response(
                {'error': 'Client is blocked'}, status=status.HTTP_403_FORBIDDEN,
            )

        engine = PricingEngine()
        total = Decimal('0')

        with transaction.atomic():
            order = Order.objects.create(
                order_number=generate_order_number(),
                client=client,
                currency=client.currency.code,
                notes=request.data.get('notes', ''),
            )

            for line in items_data:
                try:
                    product = Product.objects.select_related('brand', 'product_group').get(pk=line['product'])
                    qty = Decimal(str(line['quantity']))
                except (KeyError, Product.DoesNotExist, InvalidOperation) as e:
                    transaction.set_rollback(True)
                    return Response(
                        {'error': f'Invalid item: {e}'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if qty <= 0:
                    transaction.set_rollback(True)
                    return Response(
                        {'error': 'Quantity must be positive'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                # Find cheapest supplier offer in client's currency
                offers = (
                    SupplierPrice.objects
                    .select_related('supplier', 'supplier__currency')
                    .filter(product=product, quantity__gt=0)
                )
                if not offers.exists():
                    transaction.set_rollback(True)
                    return Response(
                        {'error': f'No supplier offers for {product}'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                # Sort by price in client currency
                best = min(offers, key=lambda o: engine._to_client_currency(
                    o.price, o.supplier.currency, client.currency,
                ))

                result = engine.calculate(product, client, best)

                item = OrderItem(
                    order=order, product=product,
                    quantity=qty,
                    unit_price=result.final_price,
                    price_breakdown=result.to_dict(),
                )
                item.save()
                total += item.total

            order.total_amount = total.quantize(Decimal('0.01'))
            order.save(update_fields=['total_amount', 'updated_at'])
            OrderStatusLog.objects.create(
                order=order, from_status='', to_status='new',
                user=request.user if request.user.is_authenticated else None,
                comment='Заказ создан',
            )

        return Response(OrderSerializer(order).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'])
    def distribute(self, request, pk=None):
        """POST /api/v1/orders/{id}/distribute/ — запустить Order Router."""
        order = self.get_object()
        try:
            user = request.user if request.user.is_authenticated else None
            result = OrderRouter(order).distribute(user=user)
        except ValueError as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result.to_dict(), status=(
            status.HTTP_200_OK if result.success else status.HTTP_400_BAD_REQUEST
        ))

    @action(detail=True, methods=['post'])
    def change_status(self, request, pk=None):
        """POST /api/v1/orders/{id}/change_status/ {"status": "confirmed", "comment": "..."}"""
        order = self.get_object()
        new_status = request.data.get('status')
        valid = dict(Order.STATUS_CHOICES)
        if new_status not in valid:
            return Response(
                {'error': f'Invalid status. Must be one of: {list(valid.keys())}'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        old_status = order.status
        with transaction.atomic():
            order.status = new_status
            order.save(update_fields=['status', 'updated_at'])
            OrderStatusLog.objects.create(
                order=order, from_status=old_status, to_status=new_status,
                user=request.user if request.user.is_authenticated else None,
                comment=request.data.get('comment', ''),
            )
        return Response(OrderSerializer(order).data)


class PurchaseOrderViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = PurchaseOrder.objects.select_related('supplier').prefetch_related('items__product__brand').all()
    serializer_class = PurchaseOrderSerializer
    filterset_fields = ['status', 'supplier']
