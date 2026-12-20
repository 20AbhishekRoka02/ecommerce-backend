from io import BytesIO, StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import zipfile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient
from shop.bulk_import import (
    BulkImportError,
    export_products,
    execute_import,
    preview_import,
)
from shop.models import (
    Category,
    CompanyConfig,
    Product,
    ProductImage,
    ProductVideo,
    validate_product_video,
)
from shop.serializers import ProductSerializer


class MediaFilesTests(SimpleTestCase):
    def test_media_fields_store_paths_relative_to_media_root(self):
        category = Category(name="Sensors")
        company_config = CompanyConfig()

        self.assertEqual(
            Path(
                Category._meta.get_field("image").generate_filename(
                    category, "sensors.png"
                )
            ).as_posix(),
            "cateogry/sensors.png",
        )
        for field_name in ("logo", "favicon"):
            with self.subTest(field=field_name):
                self.assertEqual(
                    Path(
                        CompanyConfig._meta.get_field(
                            field_name
                        ).generate_filename(company_config, "business.png")
                    ).as_posix(),
                    "assets/business.png",
                )
        self.assertEqual(
            Path(
                CompanyConfig._meta.get_field(
                    "hero_background_image"
                ).generate_filename(company_config, "hero-background.webp")
            ).as_posix(),
            "company/hero-background.webp",
        )

    def test_media_route_serves_files_from_media_root(self):
        with TemporaryDirectory() as media_root:
            image_path = Path(media_root) / "cateogry" / "sensors.png"
            image_path.parent.mkdir()
            image_path.write_bytes(b"test image")

            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.get("/media/cateogry/sensors.png")
                try:
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(
                        b"".join(response.streaming_content), b"test image"
                    )
                finally:
                    response.close()


class ProductSerializerTests(SimpleTestCase):
    def test_product_includes_ordered_image_details(self):
        category = SimpleNamespace(
            id=3,
            name="Sensors",
            slug="sensors",
            image=None,
            display_order=1,
            is_active=True,
        )
        product = SimpleNamespace(
            id=12,
            title="Sensor Module",
            slug="sensor-module",
            sku="SNS-001",
            category=category,
            moq="10 Pcs",
            badge=None,
            short_description="Industrial sensor module",
            specifications=[
                SimpleNamespace(
                    id=31,
                    name="Output",
                    value="4-20mA",
                    sort_order=0,
                )
            ],
            is_featured=False,
            is_active=True,
            images=[
                SimpleNamespace(
                    id=21,
                    image=SimpleNamespace(
                        url="http://testserver/media/products/first.png"
                    ),
                    alt_text="Front view",
                    sort_order=0,
                ),
                SimpleNamespace(
                    id=22,
                    image=SimpleNamespace(
                        url="http://testserver/media/products/second.png"
                    ),
                    alt_text="Back view",
                    sort_order=1,
                ),
            ],
            videos=[],
        )

        data = ProductSerializer(product).data

        self.assertEqual(len(data["images"]), 2)
        self.assertEqual(data["images"][0]["id"], 21)
        self.assertEqual(
            data["images"][0]["image"],
            "http://testserver/media/products/first.png",
        )
        self.assertEqual(data["images"][0]["alt_text"], "Front view")
        self.assertEqual(data["images"][1]["sort_order"], 1)
        self.assertEqual(
            data["specifications"],
            [{"id": 31, "name": "Output", "value": "4-20mA", "sort_order": 0}],
        )
        self.assertEqual(data["videos"], [])

    def test_product_includes_only_active_videos_sorted_by_order(self):
        category = SimpleNamespace(
            id=3,
            name="Sensors",
            slug="sensors",
            image=None,
            display_order=1,
            is_active=True,
        )
        product = SimpleNamespace(
            id=12,
            title="Sensor Module",
            slug="sensor-module",
            sku="SNS-001",
            category=category,
            moq="10 Pcs",
            badge=None,
            short_description="Industrial sensor module",
            specifications=[],
            is_featured=False,
            is_active=True,
            images=[],
            videos=[
                SimpleNamespace(
                    id=42,
                    title="Sensor overview",
                    file=SimpleNamespace(
                        url="/media/products/videos/sensor.mp4",
                    ),
                    poster=SimpleNamespace(
                        url="/media/products/videos/posters/sensor.jpg",
                    ),
                    mime_type="video/mp4",
                    sort_order=2,
                    is_active=True,
                ),
                SimpleNamespace(
                    id=41,
                    title="Installation",
                    file=SimpleNamespace(
                        url="/media/products/videos/install.webm",
                    ),
                    poster=None,
                    mime_type="video/webm",
                    sort_order=1,
                    is_active=True,
                ),
                SimpleNamespace(
                    id=40,
                    title="Inactive",
                    file=SimpleNamespace(
                        url="/media/products/videos/inactive.mp4",
                    ),
                    poster=None,
                    mime_type="video/mp4",
                    sort_order=0,
                    is_active=False,
                ),
            ],
        )

        data = ProductSerializer(product).data

        self.assertEqual(
            [video["id"] for video in data["videos"]],
            [41, 42],
        )
        self.assertEqual(
            data["videos"][0]["file_url"],
            "/media/products/videos/install.webm",
        )
        self.assertIsNone(data["videos"][0]["poster_url"])
        self.assertEqual(
            data["videos"][1]["poster_url"],
            "/media/products/videos/posters/sensor.jpg",
        )


class ProductVideoValidationTests(SimpleTestCase):
    def test_rejects_non_video_extension(self):
        upload = SimpleUploadedFile(
            "notes.txt",
            b"not a video",
            content_type="text/plain",
        )

        with self.assertRaises(ValidationError):
            validate_product_video(upload)

    def test_accepts_mp4_upload(self):
        upload = SimpleUploadedFile(
            "demo.mp4",
            b"video",
            content_type="video/mp4",
        )

        validate_product_video(upload)


class CompanyConfigAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.config = CompanyConfig.objects.create(
            business_name="IR Electronics",
            tagline="Innovative Technology",
            logo="assets/logo.png",
            favicon="assets/favicon.ico",
            hero_badge_text="B2B Wholesale",
            hero_title="Industrial Components",
            phone_number="9800000000",
            whatsapp_number="9800000000",
            email="info@example.com",
        )

    def test_patch_hero_background_image_returns_absolute_url(self):
        image_buffer = BytesIO()
        Image.new("RGB", (1920, 1080), "navy").save(
            image_buffer,
            format="PNG",
        )
        upload = SimpleUploadedFile(
            "hero-background.png",
            image_buffer.getvalue(),
            content_type="image/png",
        )

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.patch(
                    f"/api/shop/companyconfig/{self.config.pk}/",
                    {"hero_background_image": upload},
                    format="multipart",
                )

                self.assertEqual(response.status_code, 200)
                hero_url = response.json()["hero_background_image"]
                self.assertIn(
                    "/media/company/hero-background",
                    hero_url,
                )
                self.assertTrue(hero_url.startswith("http://testserver"))

    def test_patch_can_clear_hero_background_image(self):
        response = self.client.patch(
            f"/api/shop/companyconfig/{self.config.pk}/",
            {"hero_background_image": None},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["hero_background_image"])


class SlugifyOnSaveTests(TestCase):
    def test_category_slug_is_slugified_on_save(self):
        category = Category.objects.create(
            name="Chargers",
            slug="Fast Charge Accessories!",
            display_order=1,
            is_active=True,
        )

        self.assertEqual(category.slug, "fast-charge-accessories")

    def test_product_slug_is_slugified_on_save(self):
        category = Category.objects.create(
            name="Chargers",
            slug="chargers",
            display_order=1,
            is_active=True,
        )
        product = Product.objects.create(
            title="USB-C Charger",
            slug="USB-C 45W Charger!",
            sku="USB-C-45W",
            category=category,
            moq="1",
            short_description="Fast charger",
            is_featured=False,
            is_active=True,
        )

        self.assertEqual(product.slug, "usb-c-45w-charger")

    def test_slug_is_slugified_when_saving_selected_fields(self):
        category = Category.objects.create(
            name="Chargers",
            slug="chargers",
            display_order=1,
            is_active=True,
        )
        category.slug = "Fast Charge!"
        category.save(update_fields=["name"])
        category.refresh_from_db()

        self.assertEqual(category.slug, "fast-charge")


class SeedSampleDataCommandTests(TestCase):
    def test_seeded_images_are_saved_under_media_root(self):
        with TemporaryDirectory() as directory:
            media_root = Path(directory)
            with override_settings(MEDIA_ROOT=media_root):
                call_command("seed_sample_data", stdout=StringIO())

                config = CompanyConfig.objects.get(pk=1)
                images = [
                    config.logo,
                    config.favicon,
                    config.hero_background_image,
                    *(
                        category.image
                        for category in Category.objects.all()
                    ),
                    *(
                        product_image.image
                        for product_image in ProductImage.objects.all()
                    ),
                ]

                self.assertTrue(images)
                for image in images:
                    image_path = Path(image.path).resolve()
                    self.assertTrue(image_path.is_relative_to(media_root.resolve()))
                    self.assertTrue(image_path.is_file())

    def test_seeded_product_specifications_are_ordered_rows(self):
        with TemporaryDirectory() as directory:
            with override_settings(MEDIA_ROOT=directory):
                call_command("seed_sample_data", stdout=StringIO())

        product = Product.objects.get(sku="IR-SMPS-2410")
        specifications = list(product.specifications.all())

        self.assertEqual(
            [(spec.name, spec.value, spec.sort_order) for spec in specifications],
            [
                ("Input Voltage", "180-264V AC", 0),
                ("Output", "24V DC / 10A (240W)", 1),
                ("Cooling", "Natural Convection", 2),
                ("Certification", "CE / RoHS", 3),
            ],
        )

    def test_seeded_video_scenarios(self):
        with TemporaryDirectory() as directory:
            with override_settings(MEDIA_ROOT=directory):
                call_command("seed_sample_data", stdout=StringIO())

        smps = Product.objects.get(sku="IR-SMPS-2410")
        active_videos = smps.videos.filter(is_active=True).order_by(
            "sort_order",
            "id",
        )
        self.assertEqual(
            [video.title for video in active_videos],
            ["SMPS product demonstration", "SMPS installation guide"],
        )
        self.assertEqual(
            [video.sort_order for video in active_videos],
            [1, 2],
        )

        power_module = Product.objects.get(sku="IR-PSU-1220")
        self.assertFalse(power_module.videos.filter(is_active=True).exists())


class BulkProductImportTests(TestCase):
    def make_zip(self, csv_text, files=None):
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("products.csv", csv_text)
            for name, data in (files or {}).items():
                archive.writestr(name, data)
        return buffer.getvalue()

    def make_image(self, color=(20, 40, 60)):
        buffer = BytesIO()
        image = Image.new("RGB", (20, 20), color)
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def save_zip(self, data):
        temp = TemporaryDirectory()
        path = Path(temp.name) / "bulk.zip"
        path.write_bytes(data)
        self.addCleanup(temp.cleanup)
        return str(path)

    def test_preview_reports_missing_category_and_generates_sku(self):
        csv_text = (
            "title,category_name,moq,short_description,is_featured,is_active\n"
            "USB-C Charger,Chargers,10 Pcs,Fast charger,true,true\n"
        )
        zip_path = self.save_zip(self.make_zip(csv_text))

        preview = preview_import(zip_path)

        self.assertEqual(preview.errors, [])
        self.assertEqual(len(preview.rows), 1)
        self.assertTrue(preview.rows[0].generated_sku)
        self.assertEqual(preview.missing_categories, ["Chargers"])

    def test_existing_and_duplicate_supplied_skus_are_rejected(self):
        category = Category.objects.create(
            name="Chargers",
            display_order=1,
            is_active=True,
        )
        Product.objects.create(
            title="Existing Charger",
            sku="CHG-001",
            category=category,
            moq="1",
            short_description="Existing",
            is_featured=False,
            is_active=True,
        )
        csv_text = (
            "title,sku,category_name,moq,short_description,is_featured,is_active\n"
            "Existing conflict,CHG-001,Chargers,1,Conflict,true,true\n"
            "Duplicate,CHG-002,Chargers,1,First,true,true\n"
            "Duplicate again,CHG-002,Chargers,1,Second,true,true\n"
        )
        zip_path = self.save_zip(self.make_zip(csv_text))

        preview = preview_import(zip_path)

        self.assertTrue(
            any("CHG-001" in error and "already exists" in error
                for error in preview.errors)
        )
        self.assertTrue(
            any("duplicate SKU" in error for error in preview.errors)
        )

    def test_import_creates_category_images_specs_and_video(self):
        csv_text = (
            "title,category_name,moq,badge,short_description,"
            "is_featured,is_active,image_files,specifications,"
            "video_files,video_titles,video_posters\n"
            "Sensor Module,Sensors,25 Pcs,New Arrival,Industrial sensor,"
            "true,true,sensor-front.png|sensor-back.png,"
            "\"{\"\"Output\"\":\"\"4-20mA\"\",\"\"Supply\"\":\"\"24V DC\"\"}\","
            "sensor-demo.mp4,Sensor demonstration,sensor-poster.png\n"
        )
        data = self.make_zip(
            csv_text,
            {
                "images/sensor-front.png": self.make_image(),
                "images/sensor-back.png": self.make_image((60, 40, 20)),
                "videos/sensor-demo.mp4": b"video-data",
                "posters/sensor-poster.png": self.make_image((80, 80, 80)),
            },
        )
        zip_path = self.save_zip(data)

        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                preview = preview_import(zip_path)
                self.assertEqual(preview.errors, [])
                count = execute_import(zip_path)

            self.assertEqual(count, 1)
            category = Category.objects.get(slug="sensors")
            product = Product.objects.get(title="Sensor Module")
            self.assertEqual(product.category, category)
            self.assertEqual(product.images.count(), 2)
            self.assertEqual(
                list(product.specifications.values_list("name", "value")),
                [("Output", "4-20mA"), ("Supply", "24V DC")],
            )
            video = product.videos.get()
            self.assertEqual(video.title, "Sensor demonstration")
            self.assertTrue(video.file.name.endswith(".mp4"))
            self.assertTrue(video.poster.name.endswith(".png"))

    def test_missing_referenced_image_is_rejected(self):
        csv_text = (
            "title,sku,category_name,moq,short_description,"
            "is_featured,is_active,image_files\n"
            "Sensor Module,SNS-001,Sensors,1,Sensor,true,true,missing.png\n"
        )
        zip_path = self.save_zip(self.make_zip(csv_text))

        preview = preview_import(zip_path)

        self.assertTrue(
            any("missing image 'missing.png'" in error
                for error in preview.errors)
        )

    def test_export_contains_csv_images_specs_and_videos(self):
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                category = Category.objects.create(
                    name="Sensors",
                    display_order=1,
                    is_active=True,
                )
                product = Product.objects.create(
                    title="Sensor Module",
                    sku="SNS-001",
                    category=category,
                    moq="25 Pcs",
                    short_description="Industrial sensor",
                    is_featured=True,
                    is_active=True,
                )
                product_image = ProductImage(
                    product=product,
                    alt_text="Front",
                    sort_order=0,
                )
                product_image.image.save(
                    "front.png",
                    SimpleUploadedFile(
                        "front.png",
                        self.make_image(),
                        content_type="image/png",
                    ),
                )
                product.specifications.create(
                    name="Output",
                    value="4-20mA",
                    sort_order=0,
                )
                video = ProductVideo(
                    product=product,
                    title="Sensor overview",
                    sort_order=2,
                    is_active=False,
                )
                video.file.save(
                    "sensor.mp4",
                    SimpleUploadedFile(
                        "sensor.mp4",
                        b"video-data",
                        content_type="video/mp4",
                    ),
                )
                video.poster.save(
                    "sensor-poster.png",
                    SimpleUploadedFile(
                        "sensor-poster.png",
                        self.make_image(),
                        content_type="image/png",
                    ),
                )

                zip_path = export_products(
                    Product.objects.filter(pk=product.pk)
                )
                try:
                    with zipfile.ZipFile(zip_path, "r") as archive:
                        names = archive.namelist()
                        csv_text = archive.read("products.csv").decode(
                            "utf-8-sig"
                        )
                        self.assertIn("products.csv", names)
                        self.assertTrue(
                            any(name.startswith("images/") for name in names)
                        )
                        self.assertTrue(
                            any(name.startswith("videos/") for name in names)
                        )
                        self.assertTrue(
                            any(name.startswith("posters/") for name in names)
                        )
                        self.assertIn("SNS-001", csv_text)
                        self.assertIn("Sensors", csv_text)
                        self.assertIn("Output", csv_text)
                        self.assertIn("Sensor overview", csv_text)
                        self.assertIn("false", csv_text)
                finally:
                    os.unlink(zip_path)

    def test_bad_json_specifications_are_rejected(self):
        csv_text = (
            "title,sku,category_name,moq,short_description,"
            "is_featured,is_active,specifications\n"
            "Sensor Module,SNS-001,Sensors,1,Sensor,true,true,not-json\n"
        )
        zip_path = self.save_zip(self.make_zip(csv_text))

        preview = preview_import(zip_path)

        self.assertTrue(
            any("specifications must be valid JSON" in error
                for error in preview.errors)
        )
