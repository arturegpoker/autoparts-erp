from django.contrib import admin
from .models import SupplierPriceListProfile, PriceListUpload


@admin.register(SupplierPriceListProfile)
class SupplierPriceListProfileAdmin(admin.ModelAdmin):
    list_display = ('supplier', 'sheet_name', 'header_row')
    search_fields = ('supplier__name',)


@admin.register(PriceListUpload)
class PriceListUploadAdmin(admin.ModelAdmin):
    list_display = ('supplier', 'status', 'rows_total', 'rows_ok', 'rows_errors',
                    'uploaded_at', 'processed_at')
    list_filter = ('status', 'supplier')
    readonly_fields = ('status', 'rows_total', 'rows_ok', 'rows_errors',
                       'error_sample', 'uploaded_at', 'processed_at')
