from django.db import models


class SupplierPriceListProfile(models.Model):
    """Column mapping for a supplier's price file."""
    supplier = models.OneToOneField('masterdata.Supplier', on_delete=models.CASCADE,
                                    related_name='price_list_profile')
    sheet_name = models.CharField(max_length=100, blank=True, default='')
    header_row = models.PositiveSmallIntegerField(default=1, help_text='1-based')
    mapping = models.JSONField(
        default=dict,
        help_text='Column mapping: {"article": "A", "brand": "B", "price": "E", "quantity": "F"}'
    )

    class Meta:
        verbose_name = 'Профиль прайс-листа'
        verbose_name_plural = 'Профили прайс-листов'

    def __str__(self):
        return f'{self.supplier} price list profile'


class PriceListUpload(models.Model):
    STATUS = [
        ('pending', 'В очереди'),
        ('processing', 'Обрабатывается'),
        ('done', 'Завершено'),
        ('failed', 'Ошибка'),
    ]
    supplier = models.ForeignKey('masterdata.Supplier', on_delete=models.CASCADE,
                                 related_name='uploads')
    file = models.FileField(upload_to='price_lists/')
    status = models.CharField(max_length=16, choices=STATUS, default='pending')
    rows_total = models.IntegerField(default=0)
    rows_ok = models.IntegerField(default=0)
    rows_errors = models.IntegerField(default=0)
    error_sample = models.JSONField(default=list, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-uploaded_at']
        verbose_name = 'Загрузка прайса'
        verbose_name_plural = 'Загрузки прайсов'

    def __str__(self):
        return f'{self.supplier} @ {self.uploaded_at:%Y-%m-%d %H:%M}'
