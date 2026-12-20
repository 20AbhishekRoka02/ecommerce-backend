from django.db import models
from django.core.exceptions import ValidationError
from django.utils.text import slugify
import mimetypes
import os
from django.db.models.signals import post_delete
from django.dispatch import receiver


# Create your models here.
class CompanyConfig(models.Model):
    business_name = models.CharField()
    tagline = models.CharField()
    logo = models.ImageField(upload_to="assets/")
    favicon = models.ImageField(upload_to="assets/")
    hero_badge_text = models.CharField()
    hero_title = models.CharField()
    hero_background_image = models.ImageField(
        upload_to="company/",
        blank=True,
        null=True,
    )
    phone_number = models.CharField()
    whatsapp_number = models.CharField()
    email = models.EmailField()
    address = models.TextField(blank=True, null=True)
    map_latitude = models.DecimalField(max_digits=10, decimal_places=8,
                                       blank=True, null=True)
    map_longitude = models.DecimalField(max_digits=11, decimal_places=8,
                                        blank=True, null=True)
    google_maps_embed_url = models.URLField(blank=True, null=True)


class Category(models.Model):
    name = models.CharField()
    slug = models.SlugField(unique=True, editable=False, blank=True)
    image = models.ImageField(upload_to="cateogry/", blank=True,
                              null=True)
    display_order = models.PositiveIntegerField()
    is_active = models.BooleanField()

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields and "name" in update_fields:
            name_slug = slugify(self.name)
            self.slug = (
                slugify(self.slug)
                if self.slug and self.slug != name_slug
                else name_slug
            )
        elif self.slug:
            self.slug = slugify(self.slug)
        else:
            self.slug = slugify(self.name)
        if update_fields:
            kwargs["update_fields"] = set(update_fields) | {"slug"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name}"

class Product(models.Model):
    class BadgeChoice(models.TextChoices):
        NEW_ARRIVAL = "New Arrival", ("New Arrival")
        BULK_DEAL = "Bulk Deal", ("Bulk Deal")
        TRENDING = "Trending", ("Trending")
        BEST_SELLER = "Best Seller", ("Best Seller")

    title = models.CharField()
    slug = models.SlugField(unique=True, editable=False, blank=True)
    sku = models.CharField(db_index=True)
    category = models.ForeignKey(Category, related_name="products",
                                 on_delete=models.CASCADE)
    moq = models.CharField()
    badge = models.CharField(choices=BadgeChoice.choices, blank=True,
                             null=True)
    short_description = models.TextField()
    is_featured = models.BooleanField()
    is_active = models.BooleanField()

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields and "title" in update_fields:
            title_slug = slugify(self.title)
            self.slug = (
                slugify(self.slug)
                if self.slug and self.slug != title_slug
                else title_slug
            )
        elif self.slug:
            self.slug = slugify(self.slug)
        else:
            self.slug = slugify(self.title)
        if update_fields:
            kwargs["update_fields"] = set(update_fields) | {"slug"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title}"

class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE,
                                related_name="images")
    image = models.ImageField(upload_to="products/%Y/%m/")
    alt_text = models.CharField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.product.title} - Image {self.id}"


class ProductSpecification(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="specifications",
    )
    name = models.CharField(
        max_length=120,
        help_text="e.g., Input Voltage, Output, Warranty",
    )
    value = models.TextField(
        help_text="e.g., 180-264V AC, 24V DC / 10A",
    )
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.name}: {self.value}"


def validate_product_video(file):
    max_size = 50 * 1024 * 1024
    if file.size > max_size:
        raise ValidationError("Video files may not exceed 50 MB.")

    extension = os.path.splitext(file.name)[1].lower()
    if extension not in (".mp4", ".webm"):
        raise ValidationError("Only MP4 and WebM video files are supported.")

    content_type = getattr(file, "content_type", None)
    if content_type and content_type not in (
        "video/mp4",
        "video/webm",
        "application/octet-stream",
    ):
        raise ValidationError("Only MP4 and WebM video files are supported.")


class ProductVideo(models.Model):
    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="videos",
    )
    title = models.CharField(max_length=255, blank=True, null=True)
    file = models.FileField(
        upload_to="products/videos/",
        validators=[validate_product_video],
    )
    poster = models.ImageField(
        upload_to="products/videos/posters/",
        blank=True,
        null=True,
    )
    mime_type = models.CharField(max_length=100, blank=True, null=True)
    sort_order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def save(self, *args, **kwargs):
        if self.file:
            content_type = getattr(self.file, "content_type", None)
            if content_type:
                self.mime_type = content_type
            elif not self.mime_type:
                guessed_type, _ = mimetypes.guess_type(self.file.name)
                self.mime_type = guessed_type
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.title} - Video {self.id}"


@receiver(post_delete, sender=ProductVideo)
def delete_product_video_files(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)
    if instance.poster:
        instance.poster.delete(save=False)
