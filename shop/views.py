from rest_framework.mixins import (
    ListModelMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
)
from rest_framework.viewsets import GenericViewSet, ReadOnlyModelViewSet
from django.db.models import Prefetch
from shop.models import Product, Category, CompanyConfig, ProductVideo
from shop.serializers import ProductSerializer, CategorySerializer, CompanyConfigSerializer
from rest_framework.pagination import PageNumberPagination

class ProductViewSet(ReadOnlyModelViewSet):
    queryset = Product.objects.select_related("category").prefetch_related(
        "images",
        "specifications",
        Prefetch(
            "videos",
            queryset=ProductVideo.objects.filter(is_active=True).order_by(
                "sort_order",
                "id",
            ),
            to_attr="active_videos",
        ),
    )
    serializer_class = ProductSerializer
    pagination_class = PageNumberPagination

class CategoryViewSet(ReadOnlyModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer

class CompanyConfigViewSet(
    ListModelMixin,
    RetrieveModelMixin,
    UpdateModelMixin,
    GenericViewSet,
):
    queryset = CompanyConfig.objects.all()
    serializer_class = CompanyConfigSerializer


# Backward-compatible name for existing imports.
ComapanyConfigViewSet = CompanyConfigViewSet