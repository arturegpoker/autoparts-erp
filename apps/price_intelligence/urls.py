from django.urls import path
from . import views

urlpatterns = [
    path('upload/', views.PriceListUploadView.as_view(), name='price-list-upload'),
]
