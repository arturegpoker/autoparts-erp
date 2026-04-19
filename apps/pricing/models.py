"""
Pricing module: rules, coefficients, rounding, discounts, contracts, promos, cache, history.
Implements the ERD from the design discussion.
"""
from decimal import Decimal
from django.db import models


class RoundingStrategy(models.Model):
    ALGORITHMS = [
        ('none', 'Без округления'),
        ('math', 'Математическое до целого'),
        ('up', 'Вверх до целого'),
        ('tens', 'До десятков'),
        ('psychological_99', 'Психологическое .99'),
        ('psychological_95', 'Психологическое .95'),
        ('psychological_90', 'Психологическое .90'),
    ]
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=100)
    algorithm = models.CharField(max_length=32, choices=ALGORITHMS)
    params = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = 'Стратегия округления'
        verbose_name_plural = 'Стратегии округления'

    def __str__(self):
        return self.name


class PricingRule(models.Model):
    """
    Hierarchical rule. Priority is a free integer (10, 20, 30...),
    lower number = higher precedence. Null FK = rule applies to any.
    """
    LEVEL_CHOICES = [
        ('product_client', 'Индивидуальная цена артикула'),
        ('brand_group', 'Бренд + Товарная группа'),
        ('brand', 'Бренд'),
        ('product_group', 'Товарная группа'),
        ('matrix', 'Общая матрица диапазонов'),
    ]

    name = models.CharField(max_length=200)
    priority = models.IntegerField(db_index=True, help_text='Lower = higher priority')
    level = models.CharField(max_length=32, choices=LEVEL_CHOICES)

    # targeting (any can be null → matches any)
    product = models.ForeignKey('masterdata.Product', on_delete=models.CASCADE,
                                null=True, blank=True, related_name='pricing_rules')
    brand = models.ForeignKey('masterdata.Brand', on_delete=models.CASCADE,
                              null=True, blank=True, related_name='pricing_rules')
    product_group = models.ForeignKey('masterdata.ProductGroup', on_delete=models.CASCADE,
                                      null=True, blank=True, related_name='pricing_rules')
    client_group = models.ForeignKey('masterdata.ClientGroup', on_delete=models.CASCADE,
                                     null=True, blank=True, related_name='pricing_rules')

    # Markup (used for non-matrix levels)
    markup_percent = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    # Or fixed price (for product_client level)
    fixed_price = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)

    # Safety bounds
    floor_margin_percent = models.DecimalField(max_digits=6, decimal_places=2,
                                               default=Decimal('5.00'),
                                               help_text='Min margin over purchase price')
    ceiling_markup_percent = models.DecimalField(max_digits=6, decimal_places=2,
                                                 default=Decimal('100.00'))

    rounding = models.ForeignKey(RoundingStrategy, on_delete=models.PROTECT,
                                 null=True, blank=True, related_name='rules')

    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['priority', '-created_at']
        indexes = [
            models.Index(fields=['level', 'is_active']),
            models.Index(fields=['priority', 'is_active']),
        ]
        verbose_name = 'Правило ценообразования'
        verbose_name_plural = 'Правила ценообразования'

    def __str__(self):
        return f'[{self.priority}] {self.name}'


class PriceRangeMatrix(models.Model):
    """Rows of the 'общая матрица' for matrix-level rules."""
    rule = models.ForeignKey(PricingRule, on_delete=models.CASCADE, related_name='matrix_rows')
    price_from = models.DecimalField(max_digits=14, decimal_places=2)
    price_to = models.DecimalField(max_digits=14, decimal_places=2,
                                   help_text='Exclusive upper bound; use 99999999 for open end')
    markup_percent = models.DecimalField(max_digits=6, decimal_places=2)

    class Meta:
        ordering = ['rule', 'price_from']
        verbose_name = 'Строка матрицы цен'
        verbose_name_plural = 'Строки матрицы цен'


class RuleCoefficients(models.Model):
    """Optional multipliers applied on top of markup."""
    rule = models.OneToOneField(PricingRule, on_delete=models.CASCADE, related_name='coefficients')
    delivery_coef = models.DecimalField(max_digits=5, decimal_places=3, default=Decimal('1.000'))
    reliability_coef = models.DecimalField(max_digits=5, decimal_places=3, default=Decimal('1.000'))
    currency_hedge = models.DecimalField(max_digits=5, decimal_places=3, default=Decimal('1.000'))

    class Meta:
        verbose_name = 'Коэффициенты правила'
        verbose_name_plural = 'Коэффициенты правил'


class ClientDiscount(models.Model):
    """Individual discount for a specific client (not a group change)."""
    client = models.ForeignKey('masterdata.Client', on_delete=models.CASCADE,
                               related_name='discounts')
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Скидка клиента'
        verbose_name_plural = 'Скидки клиентов'

    def __str__(self):
        return f'{self.client} -{self.percent}%'


class ContractPrice(models.Model):
    """Legally binding fixed price agreed with a client."""
    client = models.ForeignKey('masterdata.Client', on_delete=models.CASCADE,
                               related_name='contract_prices')
    product = models.ForeignKey('masterdata.Product', on_delete=models.CASCADE,
                                related_name='contract_prices')
    fixed_price = models.DecimalField(max_digits=14, decimal_places=4)
    valid_from = models.DateField()
    valid_to = models.DateField()
    contract_ref = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [('client', 'product', 'valid_from')]
        indexes = [models.Index(fields=['client', 'product', 'is_active'])]
        verbose_name = 'Договорная цена'
        verbose_name_plural = 'Договорные цены'


class PromoCampaign(models.Model):
    name = models.CharField(max_length=200)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Промо-кампания'
        verbose_name_plural = 'Промо-кампании'

    def __str__(self):
        return self.name


class PromoItem(models.Model):
    campaign = models.ForeignKey(PromoCampaign, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('masterdata.Product', on_delete=models.CASCADE,
                                related_name='promo_items')
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        unique_together = [('campaign', 'product')]
        verbose_name = 'Позиция промо'
        verbose_name_plural = 'Позиции промо'


class PriceCache(models.Model):
    """Pre-calculated price per (product, client_group). Also mirrored in Redis."""
    product = models.ForeignKey('masterdata.Product', on_delete=models.CASCADE,
                                related_name='price_cache')
    client_group = models.ForeignKey('masterdata.ClientGroup', on_delete=models.CASCADE,
                                     related_name='price_cache')
    final_price = models.DecimalField(max_digits=14, decimal_places=4)
    breakdown = models.JSONField(default=dict, blank=True,
                                 help_text='Step-by-step calculation trace')
    calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('product', 'client_group')]
        indexes = [models.Index(fields=['product', 'client_group'])]
        verbose_name = 'Кэш цен'
        verbose_name_plural = 'Кэш цен'


class PriceHistory(models.Model):
    """Audit log of actual price changes that affected clients."""
    product = models.ForeignKey('masterdata.Product', on_delete=models.CASCADE,
                                related_name='price_history')
    client_group = models.ForeignKey('masterdata.ClientGroup', on_delete=models.CASCADE,
                                     null=True, blank=True, related_name='price_history')
    old_price = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    new_price = models.DecimalField(max_digits=14, decimal_places=4)
    reason = models.CharField(max_length=200)
    triggered_by_rule = models.ForeignKey(PricingRule, on_delete=models.SET_NULL,
                                          null=True, blank=True, related_name='history')
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at']
        indexes = [models.Index(fields=['product', '-changed_at'])]
        verbose_name = 'История цен'
        verbose_name_plural = 'История цен'
