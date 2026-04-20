from django.contrib import admin
from .models import Order, OrderItem, PurchaseOrder, PurchaseOrderItem, OrderStatusLog


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('total', 'created_at')
    autocomplete_fields = ('product',)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'client', 'status', 'total_amount', 'currency', 'created_at')
    list_filter = ('status', 'currency')
    search_fields = ('order_number', 'client__name')
    date_hierarchy = 'created_at'
    inlines = [OrderItemInline]
    readonly_fields = ('created_at', 'updated_at', 'total_amount')


@admin.register(OrderStatusLog)
class OrderStatusLogAdmin(admin.ModelAdmin):
    list_display = ('order', 'from_status', 'to_status', 'user', 'created_at')
    list_filter = ('to_status',)
    readonly_fields = ('order', 'from_status', 'to_status', 'user', 'comment', 'created_at')


class PurchaseOrderItemInline(admin.TabularInline):
    model = PurchaseOrderItem
    extra = 0
    readonly_fields = ('total', 'created_at')
    autocomplete_fields = ('product',)
    raw_id_fields = ('order_item',)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ('purchase_number', 'supplier', 'status', 'total_amount', 'currency', 'created_at')
    list_filter = ('status', 'currency', 'supplier')
    search_fields = ('purchase_number', 'supplier__name', 'notes')
    date_hierarchy = 'created_at'
    inlines = [PurchaseOrderItemInline]
    readonly_fields = ('created_at', 'updated_at', 'total_amount')
