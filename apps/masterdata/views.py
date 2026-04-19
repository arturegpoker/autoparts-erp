from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Product, Brand, Client, Supplier, SupplierPrice
from .serializers import (
    ProductSerializer, BrandSerializer, ClientSerializer,
    SupplierSerializer, SupplierPriceSerializer,
)
from .normalizers import normalize_article, normalize_brand
from apps.pricing.engine import PricingEngine


class BrandViewSet(viewsets.ModelViewSet):
    queryset = Brand.objects.all()
    serializer_class = BrandSerializer


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related('brand', 'product_group').all()
    serializer_class = ProductSerializer
    filterset_fields = ['brand', 'product_group']
    search_fields = ['clean_article', 'original_article', 'name_short']


class ClientViewSet(viewsets.ModelViewSet):
    queryset = Client.objects.select_related('client_group', 'currency').all()
    serializer_class = ClientSerializer


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.select_related('currency').all()
    serializer_class = SupplierSerializer


class ProductSearchView(APIView):
    """
    GET /api/v1/products/search/?article=OC90&brand=MANN&client_id=1

    Returns product + its price for the given client (with breakdown).
    """
    def get(self, request):
        article_raw = request.query_params.get('article', '')
        brand_raw = request.query_params.get('brand', '')
        client_id = request.query_params.get('client_id')

        if not article_raw:
            return Response({'error': 'article parameter is required'},
                            status=status.HTTP_400_BAD_REQUEST)

        clean_article = normalize_article(article_raw)
        products_qs = Product.objects.select_related('brand', 'product_group').filter(
            clean_article=clean_article
        )
        if brand_raw:
            normalized = normalize_brand(brand_raw)
            products_qs = products_qs.filter(brand__name_normalized=normalized)

        products = list(products_qs[:20])
        if not products:
            return Response({'results': [], 'count': 0})

        client = None
        if client_id:
            client = get_object_or_404(Client, pk=client_id)

        results = []
        engine = PricingEngine()
        for product in products:
            item = ProductSerializer(product).data
            # find cheapest supplier offer
            best_offer = (SupplierPrice.objects
                          .select_related('supplier', 'supplier__currency')
                          .filter(product=product, quantity__gt=0)
                          .order_by('price').first())
            if best_offer:
                item['supplier_offer'] = SupplierPriceSerializer(best_offer).data
                if client:
                    price_result = engine.calculate(product=product, client=client,
                                                    supplier_offer=best_offer)
                    item['price'] = price_result.to_dict()
            results.append(item)

        return Response({'results': results, 'count': len(results)})
