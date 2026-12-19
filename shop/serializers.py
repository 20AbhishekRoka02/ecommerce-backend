from rest_framework import serializers
from shop.models import (
    Category,
    CompanyConfig,
    Product,
    ProductImage,
    ProductSpecification,
    ProductVideo,
)

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = "__all__"

class ProductImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductImage
        fields = ("id", "image", "alt_text", "sort_order")


class ProductSpecificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductSpecification
        fields = ["id", "name", "value", "sort_order"]


class ProductVideoSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    poster_url = serializers.SerializerMethodField()

    class Meta:
        model = ProductVideo
        fields = (
            "id",
            "title",
            "file_url",
            "poster_url",
            "mime_type",
            "sort_order",
            "is_active",
        )

    def get_file_url(self, obj):
        if not obj.file:
            return ""
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url

    def get_poster_url(self, obj):
        if not obj.poster:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.poster.url)
        return obj.poster.url


class ProductSerializer(serializers.ModelSerializer):
    category = CategorySerializer()
    images = ProductImageSerializer(many=True, read_only=True)
    specifications = ProductSpecificationSerializer(many=True, read_only=True)
    videos = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = "__all__"

    def get_videos(self, obj):
        active_videos = getattr(obj, "active_videos", None)
        if active_videos is None:
            videos = getattr(obj, "videos", None)
            if videos is None:
                videos = []
            elif hasattr(videos, "filter"):
                videos = videos.filter(is_active=True).order_by("sort_order", "id")
            else:
                videos = [
                    video for video in videos
                    if getattr(video, "is_active", True)
                ]
                videos = sorted(
                    videos,
                    key=lambda video: (
                        getattr(video, "sort_order", 1),
                        getattr(video, "id", 0),
                    ),
                )
        else:
            videos = active_videos

        return ProductVideoSerializer(
            videos,
            many=True,
            context=self.context,
        ).data

class CompanyConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyConfig
        fields = "__all__"