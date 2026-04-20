"""
Orders module: client orders, purchase orders to suppliers, status log.

Design notes:
 - Order.status and PurchaseOrder.status use plain CharField with choices
 - OrderItem.supplier_price_snapshot fixes the purchase price at the moment
   of distribution for margin calculation
 - PurchaseOrderItem.order_item_id provides cross-docking traceability:
   we know which client order line each supplier line fulfills
"""
from decimal import Decimal
from django.db import models
from django.conf import settings


class Order(models.Model):
    STATUS_CHOICES = [
        ('new', 'Новый'),
        ('processing', 'В обработке'),
        ('confirmed', 'Подтверждён'),
        ('in_stock', 'На складе'),
        ('shipped', 'Отгружен'),
        ('cancelled', 'Отменён'),
    ]

    order_number = models.CharField(max_length=32, unique=True, db_index=True)
    client = models.ForeignKey(
        'masterdata.Client', on_delete=models.PROTECT, related_name='orders',
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='new', db_index=True,
    )
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    currency = models.CharField(max_length=3, default='RUB')
    notes = models.TextField(blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Заказ клиента'
        verbose_name_plural = 'Заказы клиентов'

    def __str__(self):
        return f'{self.order_number} — {self.client.name}'

    def recalculate_total(self):
        total = sum((line.total for line in self.items.all()), Decimal('0'))
        self.total_amount = total.quantize(Decimal('0.01'))
        self.save(update_fields=['total_amount', 'updated_at'])


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(
        'masterdata.Product', on_delete=models.PROTECT, related_name='order_items',
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(
        max_digits=14, decimal_places=4,
        help_text='Fixed at order creation time',
    )
    total = models.DecimalField(max_digits=14, decimal_places=2)
    price_breakdown = models.JSONField(
        default=dict, blank=True,
        help_text='Breakdown trace from PricingEngine at time of ordering',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['order'])]
        verbose_name = 'Позиция заказа'
        verbose_name_plural = 'Позиции заказа'

    def __str__(self):
        return f'{self.product} × {self.quantity}'

    def save(self, *args, **kwargs):
        # Keep total consistent with quantity × unit_price on each save
        self.total = (self.quantity * self.unit_price).quantize(Decimal('0.01'))
        super().save(*args, **kwargs)


class OrderStatusLog(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_logs')
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='status_changes',
    )
    comment = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['order', '-created_at'])]
        verbose_name = 'Запись об изменении статуса'
        verbose_name_plural = 'История статусов'

    def __str__(self):
        return f'{self.order.order_number}: {self.from_status} → {self.to_status}'


class PurchaseOrder(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Черновик'),
        ('sent', 'Отправлен'),
        ('confirmed', 'Подтверждён'),
        ('in_transit', 'В пути'),
        ('received', 'Получен'),
        ('cancelled', 'Отменён'),
    ]

    purchase_number = models.CharField(max_length=32, unique=True, db_index=True)
    supplier = models.ForeignKey(
        'masterdata.Supplier', on_delete=models.PROTECT, related_name='purchase_orders',
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='draft', db_index=True,
    )
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    currency = models.CharField(max_length=3, default='USD')
    notes = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Заказ поставщику'
        verbose_name_plural = 'Заказы поставщикам'

    def __str__(self):
        return f'{self.purchase_number} — {self.supplier.name}'


class PurchaseOrderItem(models.Model):
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.CASCADE, related_name='items',
    )
    product = models.ForeignKey(
        'masterdata.Product', on_delete=models.PROTECT, related_name='purchase_order_items',
    )
    # Link back to the client's OrderItem for cross-docking traceability
    order_item = models.ForeignKey(
        OrderItem, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='purchase_order_items',
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(
        max_digits=14, decimal_places=4,
        help_text='Purchase price from supplier in supplier currency',
    )
    total = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['purchase_order']),
            models.Index(fields=['order_item']),
        ]
        verbose_name = 'Позиция закупки'
        verbose_name_plural = 'Позиции закупок'

    def __str__(self):
        return f'{self.product} × {self.quantity}'

    def save(self, *args, **kwargs):
        self.total = (self.quantity * self.unit_price).quantize(Decimal('0.01'))
        super().save(*args, **kwargs)
