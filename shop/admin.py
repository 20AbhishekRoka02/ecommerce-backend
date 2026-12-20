from django.contrib import admin
from django import forms
from django.contrib import messages
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.urls import path
import os
import time

from .bulk_import import (
    BulkImportError,
    execute_import,
    export_products,
    preview_import,
    save_uploaded_zip,
)
from shop.models import (
    CompanyConfig,
    Category,
    Product,
    ProductImage,
    ProductSpecification,
    ProductVideo,
)


class BulkProductUploadForm(forms.Form):
    zip_file = forms.FileField(
        label="Bulk product ZIP",
        help_text="ZIP containing products.csv plus images/, videos/, and posters/ folders.",
    )


class CompanyConfigAdmin(admin.ModelAdmin):
    list_display = ('business_name', 'phone_number')

    def has_add_permission(self, request):
        return not CompanyConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class ProductSpecificationInline(admin.TabularInline):
    model = ProductSpecification
    extra = 3
    fields = ["name", "value", "sort_order"]


class ProductVideoInline(admin.TabularInline):
    model = ProductVideo
    extra = 1
    fields = [
        "title",
        "file",
        "poster",
        "mime_type",
        "sort_order",
        "is_active",
    ]


class ProductAdmin(admin.ModelAdmin):
    list_display = ["title", "category", "badge", "is_featured", "is_active"]
    inlines = [
        ProductImageInline,
        ProductSpecificationInline,
        ProductVideoInline,
    ]
    change_list_template = "admin/shop/product/change_list.html"
    actions = ["export_selected_products"]

    @admin.action(description="Export selected products as ZIP")
    def export_selected_products(self, request, queryset):
        try:
            return self._export_zip_response(queryset)
        except Exception as exc:
            messages.error(request, str(exc))
            return redirect("admin:shop_product_changelist")

    def _export_zip_response(self, queryset):
        zip_path = export_products(queryset)

        timestamp = time.strftime("%Y%m%d-%H%M%S")
        file_handle = open(zip_path, "rb")
        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=f"products-export-{timestamp}.zip",
        )
        response._resource_closers.append(
            lambda: os.unlink(zip_path)
            if os.path.exists(zip_path)
            else None
        )
        return response

    def bulk_export_view(self, request):
        try:
            return self._export_zip_response(
                self.model.objects.all()
            )
        except Exception as exc:
            messages.error(request, f"Could not export products: {exc}")
            return render(
                request,
                "admin/shop/product/bulk_export_error.html",
                {
                    **self.admin_site.each_context(request),
                    "title": "Bulk export failed",
                    "opts": self.model._meta,
                    "error": str(exc),
                },
            )

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "bulk-upload/",
                self.admin_site.admin_view(self.bulk_upload_view),
                name="shop_product_bulk_upload",
            ),
            path(
                "bulk-export/",
                self.admin_site.admin_view(self.bulk_export_view),
                name="shop_product_bulk_export",
            ),
        ]
        return custom_urls + urls

    def bulk_upload_view(self, request):
        session_key = "bulk_product_upload"
        form = BulkProductUploadForm()
        preview = None
        zip_path = None

        if request.method == "POST":
            action = request.POST.get("action")

            if action == "cancel":
                upload = request.session.pop(session_key, None)
                if upload and os.path.exists(upload["path"]):
                    os.unlink(upload["path"])
                messages.info(request, "The bulk product upload was cancelled.")
                form = BulkProductUploadForm()

            elif action == "confirm":
                upload = request.session.get(session_key)
                if not upload or time.time() - upload["created"] > 1800:
                    request.session.pop(session_key, None)
                    messages.error(
                        request,
                        "The preview has expired. Upload the ZIP again.",
                    )
                else:
                    zip_path = upload["path"]
                    if not os.path.isfile(zip_path):
                        request.session.pop(session_key, None)
                        messages.error(
                            request,
                            "The uploaded ZIP is no longer available.",
                        )
                    else:
                        try:
                            imported_count = execute_import(zip_path)
                            messages.success(
                                request,
                                f"Successfully imported {imported_count} product(s).",
                            )
                            request.session.pop(session_key, None)
                            os.unlink(zip_path)
                            zip_path = None
                        except BulkImportError as exc:
                            messages.error(
                                request,
                                f"Import failed. No database changes were committed: {exc}",
                            )
                        except Exception as exc:
                            messages.error(
                                request,
                                f"Import failed. No database changes were committed: {exc}",
                            )

            else:
                form = BulkProductUploadForm(request.POST, request.FILES)
                if form.is_valid():
                    previous = request.session.pop(session_key, None)
                    if previous and os.path.exists(previous["path"]):
                        os.unlink(previous["path"])

                    try:
                        zip_path = save_uploaded_zip(
                            form.cleaned_data["zip_file"]
                        )
                        preview = preview_import(zip_path)
                        if preview.errors:
                            messages.error(
                                request,
                                "The ZIP could not be previewed. Fix the errors below.",
                            )
                        else:
                            request.session[session_key] = {
                                "path": zip_path,
                                "created": time.time(),
                            }
                            messages.success(
                                request,
                                "ZIP preview is ready. Confirm to create the products.",
                            )
                    except BulkImportError as exc:
                        if zip_path and os.path.exists(zip_path):
                            os.unlink(zip_path)
                            zip_path = None
                        messages.error(request, str(exc))
                    except Exception as exc:
                        if zip_path and os.path.exists(zip_path):
                            os.unlink(zip_path)
                            zip_path = None
                        messages.error(
                            request,
                            f"Could not process the ZIP: {exc}",
                        )

        context = {
            **self.admin_site.each_context(request),
            "title": "Bulk upload products",
            "opts": self.model._meta,
            "form": form,
            "preview": preview,
            "has_confirmable_preview": (
                preview is not None
                and not preview.errors
                and session_key in request.session
            ),
        }
        return render(
            request,
            "admin/shop/product/bulk_upload.html",
            context,
        )


class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "display_order", "is_active"]


# Register your models here.
admin.site.register(CompanyConfig, CompanyConfigAdmin)
admin.site.register(Category, CategoryAdmin)
admin.site.register(Product, ProductAdmin)


@admin.register(ProductVideo)
class ProductVideoAdmin(admin.ModelAdmin):
    list_display = [
        "title",
        "product",
        "mime_type",
        "sort_order",
        "is_active",
    ]
    list_filter = ["is_active", "mime_type"]