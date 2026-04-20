"""
Dashboard aggregate endpoint: all the metrics shown on the main screen.
"""
from decimal import Decimal
from datetime import timedelta
from django.db.models import Sum, Count, Q
from django.utils.timezone import now
from rest_framework.views import APIView
from rest_framework.response import Response

from apps.masterdata.models import Product, SupplierPrice, Client
from apps.orders.models import Order


class DashboardView(APIView):
    """GET /api/v1/dashboard/"""

    def get(self, request):
        today = now().date()
        month_start = today.replace(day=1)

        # Product metrics — one with any offer available
        total_products = Product.objects.count()
        in_stock_products = (
            Product.objects
            .filter(supplier_prices__quantity__gt=0)
            .distinct()
            .count()
        )

        active_clients = Client.objects.filter(is_blocked=False).count()

        # Orders
        today_orders_qs = Order.objects.filter(created_at__date=today)
        month_orders_qs = Order.objects.filter(created_at__date__gte=month_start)

        today_orders_count = today_orders_qs.count()
        pending = Order.objects.filter(status='new').count()
        processing = Order.objects.filter(status='processing').count()

        today_amount = today_orders_qs.aggregate(s=Sum('total_amount'))['s'] or Decimal('0')
        month_amount = month_orders_qs.aggregate(s=Sum('total_amount'))['s'] or Decimal('0')

        recent_orders = (
            Order.objects
            .select_related('client')
            .order_by('-created_at')[:10]
        )

        return Response({
            'metrics': {
                'total_products': total_products,
                'in_stock_products': in_stock_products,
                'active_clients': active_clients,
                'today_orders_count': today_orders_count,
                'pending_orders': pending,
                'processing_orders': processing,
                'today_orders_amount': str(today_amount.quantize(Decimal('0.01'))),
                'month_orders_amount': str(month_amount.quantize(Decimal('0.01'))),
            },
            'recent_orders': [
                {
                    'id': o.id,
                    'order_number': o.order_number,
                    'client_name': o.client.name,
                    'status': o.status,
                    'total_amount': str(o.total_amount),
                    'currency': o.currency,
                    'created_at': o.created_at.isoformat(),
                }
                for o in recent_orders
            ],
        })
