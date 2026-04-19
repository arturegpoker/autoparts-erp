from decimal import Decimal, InvalidOperation

from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.masterdata.models import Product, Client, SupplierPrice
from .models import PricingRule, ContractPrice, ClientDiscount, PromoCampaign
from .serializers import (
    PricingRuleSerializer, ContractPriceSerializer,
    ClientDiscountSerializer, PromoCampaignSerializer,
)
from .engine import PricingEngine


class PricingRuleViewSet(viewsets.ModelViewSet):
    queryset = PricingRule.objects.select_related(
        'brand', 'product_group', 'client_group', 'rounding'
    ).prefetch_related('matrix_rows', 'coefficients').all()
    serializer_class = PricingRuleSerializer
    filterset_fields = ['level', 'is_active', 'client_group', 'brand']


class ContractPriceViewSet(viewsets.ModelViewSet):
    queryset = ContractPrice.objects.select_related('client', 'product').all()
    serializer_class = ContractPriceSerializer


class ClientDiscountViewSet(viewsets.ModelViewSet):
    queryset = ClientDiscount.objects.select_related('client').all()
    serializer_class = ClientDiscountSerializer


class PromoCampaignViewSet(viewsets.ModelViewSet):
    queryset = PromoCampaign.objects.prefetch_related('items').all()
    serializer_class = PromoCampaignSerializer


class PriceSimulatorView(APIView):
    """
    POST /api/v1/pricing/simulate/
    { "product_id": 1, "client_id": 1 }  — uses best supplier offer
    or
    { "product_id": 1, "client_id": 1, "supplier_price_id": 5 } — explicit offer
    """
    def post(self, request):
        try:
            product = get_object_or_404(Product, pk=request.data.get('product_id'))
            client = get_object_or_404(Client, pk=request.data.get('client_id'))
        except Exception as e:
            return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        sp_id = request.data.get('supplier_price_id')
        if sp_id:
            offer = get_object_or_404(SupplierPrice, pk=sp_id)
        else:
            offer = (SupplierPrice.objects
                     .filter(product=product, quantity__gt=0)
                     .order_by('price').first())
            if offer is None:
                return Response({'error': 'No supplier offers for this product'},
                                status=status.HTTP_404_NOT_FOUND)

        try:
            result = PricingEngine().calculate(product, client, offer)
        except (InvalidOperation, ValueError) as e:
            return Response({'error': f'calculation failed: {e}'},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(result.to_dict())
