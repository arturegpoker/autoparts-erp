from rest_framework import serializers
from .models import Product, Brand, ProductGroup, Client, Supplier, SupplierPrice


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ['id', 'display_name', 'name_normalized', 'synonyms']


class ProductGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductGroup
        fields = ['id', 'name', 'full_path', 'parent']


class ProductSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(source='brand.display_name', read_only=True)
    group_path = serializers.CharField(source='product_group.full_path', read_only=True)

    class Meta:
        model = Product
        fields = [
            'id', 'clean_article', 'original_article', 'brand', 'brand_name',
            'product_group', 'group_path', 'barcode', 'name_short', 'name_full',
            'hs_code', 'country_of_origin', 'weight_net_kg', 'moq',
        ]


class SupplierPriceSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source='supplier.name', read_only=True)
    currency = serializers.CharField(source='supplier.currency.code', read_only=True)

    class Meta:
        model = SupplierPrice
        fields = ['supplier', 'supplier_name', 'price', 'currency', 'quantity',
                  'is_on_request', 'updated_at']


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = ['id', 'name', 'client_group', 'currency', 'credit_limit', 'balance', 'is_blocked']


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ['id', 'name', 'email', 'currency', 'cut_off_time', 'cut_off_timezone',
                  'delivery_days_min', 'delivery_days_max',
                  'confirmation_rate', 'on_time_delivery', 'defect_rate', 'is_active']
