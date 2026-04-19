from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register('brands', views.BrandViewSet)
router.register('products', views.ProductViewSet)
router.register('clients', views.ClientViewSet)
router.register('suppliers', views.SupplierViewSet)

urlpatterns = [
    path('products/search/', views.ProductSearchView.as_view(), name='product-search'),
    path('', include(router.urls)),
]
