from django.contrib import admin
from .models import (
    Currency, ExchangeRate, Brand, ProductGroup, Product,
    ClientGroup, Client, Supplier, SupplierPrice,
)


@admin.register(Currency)
class CurrencyAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'decimals')
    search_fields = ('code', 'name')


@admin.register(ExchangeRate)
class ExchangeRateAdmin(admin.ModelAdmin):
    list_display = ('currency', 'source', 'rate', 'coefficient', 'rate_date')
    list_filter = ('source', 'currency')
    date_hierarchy = 'rate_date'


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'name_normalized')
    search_fields = ('display_name', 'name_normalized', 'synonyms')


@admin.register(ProductGroup)
class ProductGroupAdmin(admin.ModelAdmin):
    list_display = ('full_path', 'parent')
    search_fields = ('name', 'full_path')


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('clean_article', 'brand', 'name_short', 'product_group', 'moq')
    list_filter = ('brand', 'product_group')
    search_fields = ('clean_article', 'original_article', 'barcode', 'name_short')
    autocomplete_fields = ('brand', 'product_group')


@admin.register(ClientGroup)
class ClientGroupAdmin(admin.ModelAdmin):
    list_display = ('code', 'name')
    search_fields = ('code', 'name')


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ('name', 'client_group', 'currency', 'balance', 'credit_limit', 'is_blocked')
    list_filter = ('client_group', 'is_blocked')
    search_fields = ('name',)


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'currency', 'cut_off_time', 'confirmation_rate', 'on_time_delivery', 'is_active')
    list_filter = ('is_active', 'currency')
    search_fields = ('name', 'email')


@admin.register(SupplierPrice)
class SupplierPriceAdmin(admin.ModelAdmin):
    list_display = ('supplier', 'product', 'price', 'quantity', 'updated_at')
    list_filter = ('supplier',)
    search_fields = ('product__clean_article', 'product__original_article')
    autocomplete_fields = ('supplier', 'product')
