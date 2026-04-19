from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register('rules', views.PricingRuleViewSet)
router.register('contracts', views.ContractPriceViewSet)
router.register('client-discounts', views.ClientDiscountViewSet)
router.register('promos', views.PromoCampaignViewSet)

urlpatterns = [
    path('simulate/', views.PriceSimulatorView.as_view(), name='price-simulator'),
    path('', include(router.urls)),
]
