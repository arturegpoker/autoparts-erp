"""
Master Data models: products, brands, product groups, clients, suppliers, currencies.
"""
from decimal import Decimal
from django.db import models


class Currency(models.Model):
    code = models.CharField(max_length=3, primary_key=True, help_text='ISO 4217, e.g. USD')
    name = models.CharField(max_length=64)
    decimals = models.PositiveSmallIntegerField(default=2)

    class Meta:
        verbose_name = 'Валюта'
        verbose_name_plural = 'Валюты'

    def __str__(self):
        return self.code


class ExchangeRate(models.Model):
    SOURCE_CHOICES = [
        ('CBR', 'ЦБ РФ'),
        ('ECB', 'ECB'),
        ('FIXED', 'Fixed'),
    ]
    currency = models.ForeignKey(Currency, on_delete=models.CASCADE, related_name='rates')
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default='CBR')
    rate = models.DecimalField(max_digits=14, decimal_places=6, help_text='rate to RUB')
    coefficient = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('1.0000'))
    rate_date = models.DateField()

    class Meta:
        unique_together = [('currency', 'source', 'rate_date')]
        indexes = [models.Index(fields=['currency', '-rate_date'])]
        verbose_name = 'Курс валюты'
        verbose_name_plural = 'Курсы валют'

    def __str__(self):
        return f'{self.currency} {self.rate} @ {self.rate_date}'

    @property
    def effective_rate(self):
        return self.rate * self.coefficient


class Brand(models.Model):
    name_normalized = models.CharField(max_length=100, unique=True)
    display_name = models.CharField(max_length=100)
    synonyms = models.JSONField(default=list, blank=True, help_text='["БОШЬ", "Robert Bosch"]')

    class Meta:
        verbose_name = 'Бренд'
        verbose_name_plural = 'Бренды'

    def __str__(self):
        return self.display_name


class ProductGroup(models.Model):
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='children')
    name = models.CharField(max_length=100)
    full_path = models.CharField(max_length=500, editable=False, blank=True)

    class Meta:
        verbose_name = 'Группа товаров'
        verbose_name_plural = 'Группы товаров'

    def save(self, *args, **kwargs):
        if self.parent:
            self.full_path = f'{self.parent.full_path} / {self.name}'
        else:
            self.full_path = self.name
        super().save(*args, **kwargs)

    def __str__(self):
        return self.full_path


class Product(models.Model):
    clean_article = models.CharField(max_length=50, db_index=True, help_text='Without special chars')
    original_article = models.CharField(max_length=100)
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name='products')
    product_group = models.ForeignKey(ProductGroup, on_delete=models.PROTECT, related_name='products')
    barcode = models.CharField(max_length=20, blank=True)
    name_short = models.CharField(max_length=200)
    name_full = models.CharField(max_length=500, blank=True)

    hs_code = models.CharField(max_length=10, blank=True, help_text='ТН ВЭД')
    country_of_origin = models.CharField(max_length=2, blank=True, help_text='ISO 3166-1 alpha-2')

    weight_net_kg = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    moq = models.PositiveIntegerField(default=1)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('clean_article', 'brand')]
        indexes = [
            models.Index(fields=['clean_article', 'brand']),
            models.Index(fields=['original_article']),
        ]
        verbose_name = 'Товар'
        verbose_name_plural = 'Товары'

    def __str__(self):
        return f'{self.brand} {self.clean_article}'


class ClientGroup(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)

    class Meta:
        verbose_name = 'Группа клиентов'
        verbose_name_plural = 'Группы клиентов'

    def __str__(self):
        return f'{self.code} ({self.name})'


class Client(models.Model):
    name = models.CharField(max_length=200)
    client_group = models.ForeignKey(ClientGroup, on_delete=models.PROTECT, related_name='clients')
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    is_blocked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Клиент'
        verbose_name_plural = 'Клиенты'

    def __str__(self):
        return self.name


class Supplier(models.Model):
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT)
    cut_off_time = models.TimeField(null=True, blank=True)
    cut_off_timezone = models.CharField(max_length=50, default='Europe/Moscow')
    delivery_days_min = models.PositiveSmallIntegerField(default=3)
    delivery_days_max = models.PositiveSmallIntegerField(default=7)

    confirmation_rate = models.DecimalField(max_digits=4, decimal_places=3, default=Decimal('0.950'))
    on_time_delivery = models.DecimalField(max_digits=4, decimal_places=3, default=Decimal('0.900'))
    defect_rate = models.DecimalField(max_digits=4, decimal_places=3, default=Decimal('0.020'))

    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Поставщик'
        verbose_name_plural = 'Поставщики'

    def __str__(self):
        return self.name

    @property
    def reliability_coefficient(self):
        """Worse supplier => higher coefficient (raises price)."""
        base = Decimal('1.00')
        if self.confirmation_rate < Decimal('0.90'):
            base += Decimal('0.03')
        if self.on_time_delivery < Decimal('0.85'):
            base += Decimal('0.05')
        if self.defect_rate > Decimal('0.03'):
            base += Decimal('0.05')
        return min(base, Decimal('1.15'))


class SupplierPrice(models.Model):
    """Current offer from supplier for a product."""
    supplier = models.ForeignKey(Supplier, on_delete=models.CASCADE, related_name='prices')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='supplier_prices')
    price = models.DecimalField(max_digits=14, decimal_places=4, help_text='in supplier currency')
    quantity = models.IntegerField(default=0)
    is_on_request = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('supplier', 'product')]
        indexes = [
            models.Index(fields=['product', 'price']),
            models.Index(fields=['supplier', '-updated_at']),
        ]
        verbose_name = 'Цена поставщика'
        verbose_name_plural = 'Цены поставщиков'

    def __str__(self):
        return f'{self.supplier} {self.product} = {self.price} {self.supplier.currency}'
