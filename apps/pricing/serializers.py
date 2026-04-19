from rest_framework import serializers
from .models import (
    PricingRule, PriceRangeMatrix, RuleCoefficients,
    ContractPrice, ClientDiscount, PromoCampaign, PromoItem,
)


class RuleCoefficientsSerializer(serializers.ModelSerializer):
    class Meta:
        model = RuleCoefficients
        fields = ['delivery_coef', 'reliability_coef', 'currency_hedge']


class PriceRangeMatrixSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceRangeMatrix
        fields = ['id', 'price_from', 'price_to', 'markup_percent']


class PricingRuleSerializer(serializers.ModelSerializer):
    coefficients = RuleCoefficientsSerializer(read_only=True)
    matrix_rows = PriceRangeMatrixSerializer(many=True, read_only=True)

    class Meta:
        model = PricingRule
        fields = [
            'id', 'name', 'priority', 'level',
            'product', 'brand', 'product_group', 'client_group',
            'markup_percent', 'fixed_price',
            'floor_margin_percent', 'ceiling_markup_percent',
            'rounding', 'valid_from', 'valid_to', 'is_active',
            'coefficients', 'matrix_rows',
        ]


class ContractPriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractPrice
        fields = ['id', 'client', 'product', 'fixed_price',
                  'valid_from', 'valid_to', 'contract_ref', 'is_active']


class ClientDiscountSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClientDiscount
        fields = ['id', 'client', 'percent', 'valid_from', 'valid_to', 'is_active']


class PromoItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PromoItem
        fields = ['id', 'product', 'discount_percent']


class PromoCampaignSerializer(serializers.ModelSerializer):
    items = PromoItemSerializer(many=True, read_only=True)

    class Meta:
        model = PromoCampaign
        fields = ['id', 'name', 'start_date', 'end_date', 'is_active', 'items']
