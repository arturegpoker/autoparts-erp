from django.contrib import admin
from .models import (
    RoundingStrategy, PricingRule, PriceRangeMatrix, RuleCoefficients,
    ClientDiscount, ContractPrice, PromoCampaign, PromoItem,
    PriceCache, PriceHistory,
)


@admin.register(RoundingStrategy)
class RoundingStrategyAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'algorithm')
    search_fields = ('code', 'name')


class PriceRangeMatrixInline(admin.TabularInline):
    model = PriceRangeMatrix
    extra = 1


class RuleCoefficientsInline(admin.StackedInline):
    model = RuleCoefficients
    extra = 0
    can_delete = True


@admin.register(PricingRule)
class PricingRuleAdmin(admin.ModelAdmin):
    list_display = ('priority', 'name', 'level', 'brand', 'product_group', 'client_group',
                    'markup_percent', 'is_active', 'valid_from', 'valid_to')
    list_filter = ('level', 'is_active', 'client_group', 'brand')
    search_fields = ('name',)
    autocomplete_fields = ('product', 'brand', 'product_group', 'client_group')
    inlines = [RuleCoefficientsInline, PriceRangeMatrixInline]
    fieldsets = (
        (None, {'fields': ('name', 'priority', 'level', 'is_active')}),
        ('Targeting', {'fields': ('product', 'brand', 'product_group', 'client_group')}),
        ('Markup', {'fields': ('markup_percent', 'fixed_price',
                               'floor_margin_percent', 'ceiling_markup_percent', 'rounding')}),
        ('Validity', {'fields': ('valid_from', 'valid_to')}),
    )


@admin.register(ClientDiscount)
class ClientDiscountAdmin(admin.ModelAdmin):
    list_display = ('client', 'percent', 'valid_from', 'valid_to', 'is_active')
    list_filter = ('is_active',)


@admin.register(ContractPrice)
class ContractPriceAdmin(admin.ModelAdmin):
    list_display = ('client', 'product', 'fixed_price', 'valid_from', 'valid_to',
                    'contract_ref', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('contract_ref', 'client__name', 'product__clean_article')


class PromoItemInline(admin.TabularInline):
    model = PromoItem
    extra = 1
    autocomplete_fields = ('product',)


@admin.register(PromoCampaign)
class PromoCampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'is_active')
    list_filter = ('is_active',)
    inlines = [PromoItemInline]


@admin.register(PriceCache)
class PriceCacheAdmin(admin.ModelAdmin):
    list_display = ('product', 'client_group', 'final_price', 'calculated_at')
    list_filter = ('client_group',)
    search_fields = ('product__clean_article',)
    readonly_fields = ('calculated_at', 'breakdown')


@admin.register(PriceHistory)
class PriceHistoryAdmin(admin.ModelAdmin):
    list_display = ('product', 'client_group', 'old_price', 'new_price', 'reason', 'changed_at')
    list_filter = ('client_group',)
    date_hierarchy = 'changed_at'
    readonly_fields = ('changed_at',)
