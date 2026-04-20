from rest_framework import serializers
from .models import Order, OrderItem, PurchaseOrder, PurchaseOrderItem, OrderStatusLog


class OrderItemSerializer(serializers.ModelSerializer):
    product_article = serializers.CharField(source='product.clean_article', read_only=True)
    product_name = serializers.CharField(source='product.name_short', read_only=True)
    brand = serializers.CharField(source='product.brand.display_name', read_only=True)

    class Meta:
        model = OrderItem
        fields = ['id', 'product', 'product_article', 'product_name', 'brand',
                  'quantity', 'unit_price', 'total', 'price_breakdown']


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    client_name = serializers.CharField(source='client.name', read_only=True)
    client_group = serializers.CharField(source='client.client_group.code', read_only=True)
    items_count = serializers.IntegerField(source='items.count', read_only=True)

    class Meta:
        model = Order
        fields = ['id', 'order_number', 'client', 'client_name', 'client_group',
                  'status', 'total_amount', 'currency', 'notes',
                  'items', 'items_count',
                  'shipped_at', 'created_at', 'updated_at']
        read_only_fields = ['order_number', 'total_amount', 'currency']


class PurchaseOrderItemSerializer(serializers.ModelSerializer):
    product_article = serializers.CharField(source='product.clean_article', read_only=True)
    brand = serializers.CharField(source='product.brand.display_name', read_only=True)

    class Meta:
        model = PurchaseOrderItem
        fields = ['id', 'product', 'product_article', 'brand',
                  'order_item', 'quantity', 'unit_price', 'total']


class PurchaseOrderSerializer(serializers.ModelSerializer):
    items = PurchaseOrderItemSerializer(many=True, read_only=True)
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)

    class Meta:
        model = PurchaseOrder
        fields = ['id', 'purchase_number', 'supplier', 'supplier_name',
                  'status', 'total_amount', 'currency', 'notes',
                  'items', 'sent_at', 'confirmed_at', 'received_at',
                  'created_at', 'updated_at']
        read_only_fields = ['purchase_number', 'total_amount']


class OrderStatusLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStatusLog
        fields = ['id', 'order', 'from_status', 'to_status', 'user', 'comment', 'created_at']
