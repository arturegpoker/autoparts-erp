from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
from .dashboard import DashboardView

router = DefaultRouter()
router.register('orders', views.OrderViewSet)
router.register('purchase-orders', views.PurchaseOrderViewSet)

urlpatterns = [
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('', include(router.urls)),
]
