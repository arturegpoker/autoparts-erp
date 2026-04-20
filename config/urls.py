from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/v1/', include('apps.masterdata.urls')),
    path('api/v1/pricing/', include('apps.pricing.urls')),
    path('api/v1/price-intelligence/', include('apps.price_intelligence.urls')),
    path('api/v1/', include('apps.orders.urls')),
]
