import csv
import io
import json
import mimetypes
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import Max
from django.utils.text import slugify
from PIL import Image

from .models import (
    Category,
    Product,
    ProductImage,
    ProductSpecification,
    ProductVideo,
    validate_product_video,
)


MAX_ZIP_BYTES = 250 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_ENTRIES = 500
MAX_PRODUCTS = 1000
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".webm"}


@dataclass
class ImportRow:
    row_number: int
    title: str
    sku: str
    category_name: str
    moq: str
    badge: str
    short_description: str
    is_featured: bool
    is_active: bool
    image_files: list[str]
    specifications: dict
    video_files: list[str]
    video_titles: list[str]
    video_posters: list[str]
    video_is_active: list[bool]
    video_sort_order: list[int]
    generated_sku: bool = False
    category_exists: bool = False


@dataclass
class ImportPreview:
    rows: list[ImportRow] = field(default_factory=list)
    missing_categories: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    image_count: int = 0
    video_count: int = 0


class BulkImportError(Exception):
    pass


class BulkExportError(Exception):
    pass


def save_uploaded_zip(uploaded_file):
    if uploaded_file.size > MAX_ZIP_BYTES:
        raise BulkImportError("The ZIP file exceeds the 250 MB upload limit.")

    uploaded_file.seek(0)
    temp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    try:
        for chunk in uploaded_file.chunks():
            temp.write(chunk)
        temp.flush()
    finally:
        temp.close()
    return temp.name


def safe_export_filename(value, fallback="item"):
    name = slugify(str(value or "")) or fallback
    return name[:100]


def read_field_file(field_file):
    if not field_file:
        return None
    try:
        field_file.open("rb")
        return field_file.read()
    except Exception as exc:
        raise BulkExportError(
            f"Could not read media file '{field_file.name}'."
        ) from exc
    finally:
        try:
            field_file.close()
        except Exception:
            pass


def export_products(queryset):
    temp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    temp.close()

    fieldnames = [
        "title",
        "sku",
        "category_name",
        "moq",
        "badge",
        "short_description",
        "is_featured",
        "is_active",
        "image_files",
        "specifications",
        "video_files",
        "video_titles",
        "video_posters",
        "video_is_active",
        "video_sort_order",
    ]

    try:
        with zipfile.ZipFile(
            temp.name,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            csv_buffer = io.StringIO(newline="")
            writer = csv.DictWriter(
                csv_buffer,
                fieldnames=fieldnames,
                extrasaction="ignore",
            )
            writer.writeheader()

            products = queryset.select_related("category").prefetch_related(
                "images",
                "specifications",
                "videos",
            ).order_by("id")

            for product_index, product in enumerate(products, start=1):
                prefix = safe_export_filename(
                    product.sku or f"{product_index}-{product.title}",
                    f"product-{product_index}",
                )
                image_files = []
                for image_index, product_image in enumerate(
                    sorted(
                        product.images.all(),
                        key=lambda item: (item.sort_order, item.pk),
                    ),
                    start=1,
                ):
                    data = read_field_file(product_image.image)
                    if data is None:
                        continue
                    original_name = PurePosixPath(
                        product_image.image.name
                    ).name
                    extension = PurePosixPath(original_name).suffix.lower()
                    if not extension:
                        extension = ".png"
                    file_name = f"{prefix}-image-{image_index}{extension}"
                    archive.writestr(
                        f"images/{file_name}",
                        data,
                    )
                    image_files.append(file_name)

                video_files = []
                video_titles = []
                video_posters = []
                video_is_active = []
                video_sort_order = []
                videos = sorted(
                    product.videos.all(),
                    key=lambda item: (item.sort_order, item.pk),
                )
                for video_index, video in enumerate(videos, start=1):
                    video_data = read_field_file(video.file)
                    if video_data is None:
                        continue
                    original_video_name = PurePosixPath(
                        video.file.name
                    ).name
                    video_extension = PurePosixPath(
                        original_video_name
                    ).suffix.lower()
                    if not video_extension:
                        video_extension = ".mp4"
                    video_name = (
                        f"{prefix}-video-{video_index}{video_extension}"
                    )
                    archive.writestr(
                        f"videos/{video_name}",
                        video_data,
                    )
                    video_files.append(video_name)
                    video_titles.append(video.title or "")
                    video_is_active.append(
                        "true" if video.is_active else "false"
                    )
                    video_sort_order.append(str(video.sort_order))

                    poster_name = ""
                    if video.poster:
                        poster_data = read_field_file(video.poster)
                        if poster_data is not None:
                            original_poster_name = PurePosixPath(
                                video.poster.name
                            ).name
                            poster_extension = PurePosixPath(
                                original_poster_name
                            ).suffix.lower()
                            if not poster_extension:
                                poster_extension = ".png"
                            poster_name = (
                                f"{prefix}-poster-{video_index}"
                                f"{poster_extension}"
                            )
                            archive.writestr(
                                f"posters/{poster_name}",
                                poster_data,
                            )
                    video_posters.append(poster_name)

                specifications = {
                    specification.name: specification.value
                    for specification in sorted(
                        product.specifications.all(),
                        key=lambda item: (item.sort_order, item.pk),
                    )
                }

                writer.writerow({
                    "title": product.title,
                    "sku": product.sku,
                    "category_name": product.category.name,
                    "moq": product.moq,
                    "badge": product.badge or "",
                    "short_description": product.short_description,
                    "is_featured": "true" if product.is_featured else "false",
                    "is_active": "true" if product.is_active else "false",
                    "image_files": "|".join(image_files),
                    "specifications": json.dumps(
                        specifications,
                        ensure_ascii=False,
                    ) if specifications else "",
                    "video_files": "|".join(video_files),
                    "video_titles": "|".join(video_titles),
                    "video_posters": "|".join(video_posters),
                    "video_is_active": "|".join(video_is_active),
                    "video_sort_order": "|".join(video_sort_order),
                })

            csv_bytes = csv_buffer.getvalue().encode("utf-8-sig")
            archive.writestr("products.csv", csv_bytes)

        return temp.name
    except Exception:
        if os.path.exists(temp.name):
            os.unlink(temp.name)
        raise


def open_safe_zip(zip_path):
    if not zipfile.is_zipfile(zip_path):
        raise BulkImportError("The uploaded file is not a valid ZIP archive.")

    archive = zipfile.ZipFile(zip_path, "r")
    entries = [entry for entry in archive.infolist() if not entry.is_dir()]
    if len(entries) > MAX_ENTRIES:
        archive.close()
        raise BulkImportError("The ZIP contains too many files.")

    total_size = sum(entry.file_size for entry in entries)
    if total_size > MAX_UNCOMPRESSED_BYTES:
        archive.close()
        raise BulkImportError("The uncompressed ZIP exceeds the 500 MB limit.")

    for entry in entries:
        name = entry.filename.replace("\\", "/")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or name.startswith("/"):
            archive.close()
            raise BulkImportError(f"Unsafe path found in ZIP: {entry.filename}")
    return archive


def split_files(value):
    if not value:
        return []
    return [item.strip().replace("\\", "/") for item in str(value).split("|") if item.strip()]


def split_aligned_files(value):
    if not value:
        return []
    return [
        item.strip().replace("\\", "/")
        for item in str(value).split("|")
    ]


def parse_bool(value, field_name, row_number):
    normalized = str(value).strip().lower()
    if normalized in ("true", "1", "yes", "y"):
        return True
    if normalized in ("false", "0", "no", "n", ""):
        return False
    raise BulkImportError(
        f"CSV row {row_number}: '{field_name}' must be true or false."
    )


def parse_specifications(value, row_number):
    if not str(value or "").strip():
        return {}
    try:
        specifications = json.loads(value)
    except json.JSONDecodeError as exc:
        raise BulkImportError(
            f"CSV row {row_number}: specifications must be valid JSON."
        ) from exc
    if not isinstance(specifications, dict):
        raise BulkImportError(
            f"CSV row {row_number}: specifications must be a JSON object."
        )
    result = {}
    for name, specification_value in specifications.items():
        clean_name = str(name).strip()
        if not clean_name:
            raise BulkImportError(
                f"CSV row {row_number}: specification names cannot be empty."
            )
        result[clean_name] = str(specification_value).strip()
    return result


def read_csv(archive):
    csv_matches = [
        name for name in archive.namelist()
        if name.replace("\\", "/").lower() == "products.csv"
    ]
    if not csv_matches:
        raise BulkImportError("The ZIP must contain a root-level products.csv file.")

    csv_bytes = archive.read(csv_matches[0])
    text = csv_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise BulkImportError("products.csv has no header row.")

    required_fields = {"title", "category_name"}
    missing_fields = required_fields - set(reader.fieldnames)
    if missing_fields:
        raise BulkImportError(
            "products.csv is missing required columns: "
            + ", ".join(sorted(missing_fields))
        )
    return reader


def build_file_map(archive):
    file_map = {}
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        name = entry.filename.replace("\\", "/").strip("/")
        parts = PurePosixPath(name).parts
        if len(parts) < 2:
            continue
        folder = parts[0].lower()
        if not folder:
            continue
        basename = PurePosixPath(name).name
        key = folder + "/" + basename
        if key in file_map:
            raise BulkImportError(f"Duplicate file name in ZIP: {basename}")
        file_map[key] = name
    return file_map


def validate_image_bytes(name, data):
    extension = PurePosixPath(name).suffix.lower()
    if extension not in IMAGE_EXTENSIONS:
        raise BulkImportError(f"Unsupported image format: {name}")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except Exception as exc:
        raise BulkImportError(f"The image is invalid or corrupt: {name}") from exc


def validate_video_bytes(name, data):
    if PurePosixPath(name).suffix.lower() not in VIDEO_EXTENSIONS:
        raise BulkImportError(f"Unsupported video format: {name}")
    if len(data) > 50 * 1024 * 1024:
        raise BulkImportError(f"The video exceeds the 50 MB limit: {name}")

    upload = SimpleUploadedFile(
        name,
        data,
        content_type=mimetypes.guess_type(name)[0] or "application/octet-stream",
    )
    try:
        validate_product_video(upload)
    finally:
        upload.close()


def category_by_name_or_slug(name):
    slug = slugify(name)
    if slug:
        category = Category.objects.filter(slug=slug).first()
        if category:
            return category
    return Category.objects.filter(name__iexact=name.strip()).first()


def unique_sku(title, existing_skus, import_skus):
    base = slugify(title).upper().replace("-", "-") or "PRODUCT"
    base = re.sub(r"[^A-Z0-9-]", "", base)
    base = f"SKU-{base}"[:90]
    candidate = base
    index = 2
    while (
        candidate in existing_skus
        or candidate in import_skus
    ):
        suffix = f"-{index}"
        candidate = f"{base[:90-len(suffix)]}{suffix}"
        index += 1
    return candidate


def unique_product_slug(title):
    base = slugify(title) or "product"
    candidate = base
    index = 2
    while Product.objects.filter(slug=candidate).exists():
        suffix = f"-{index}"
        candidate = f"{base[:48-len(suffix)]}{suffix}"
        index += 1
    return candidate


def preview_import(zip_path):
    archive = open_safe_zip(zip_path)
    try:
        reader = read_csv(archive)
        file_map = build_file_map(archive)
        preview = ImportPreview()
        supplied_skus = set()
        existing_skus = set(
            Product.objects.exclude(sku="").values_list("sku", flat=True)
        )

        for row_number, csv_row in enumerate(reader, start=2):
            if len(preview.rows) >= MAX_PRODUCTS:
                preview.errors.append(f"CSV exceeds the {MAX_PRODUCTS}-product limit.")
                break

            try:
                title = str(csv_row.get("title") or "").strip()
                category_name = str(csv_row.get("category_name") or "").strip()
                if not title:
                    raise BulkImportError(
                        f"CSV row {row_number}: title is required."
                    )
                if not category_name:
                    raise BulkImportError(
                        f"CSV row {row_number}: category_name is required."
                    )

                supplied_sku = str(csv_row.get("sku") or "").strip()
                if supplied_sku:
                    if supplied_sku in supplied_skus:
                        preview.errors.append(
                            f"CSV row {row_number}: duplicate SKU '{supplied_sku}'."
                        )
                        continue
                    if supplied_sku in existing_skus:
                        preview.errors.append(
                            f"CSV row {row_number}: SKU '{supplied_sku}' already exists."
                        )
                        continue
                    supplied_skus.add(supplied_sku)
                    sku = supplied_sku
                    generated_sku = False
                else:
                    sku = unique_sku(
                        title,
                        existing_skus,
                        supplied_skus,
                    )
                    supplied_skus.add(sku)
                    generated_sku = True

                badge = str(csv_row.get("badge") or "").strip()
                if badge and badge not in dict(Product.BadgeChoice.choices):
                    preview.errors.append(
                        f"CSV row {row_number}: badge '{badge}' is invalid."
                    )
                    continue

                image_files = split_files(csv_row.get("image_files"))
                video_files = split_files(csv_row.get("video_files"))
                video_titles = split_aligned_files(csv_row.get("video_titles"))
                video_posters = split_aligned_files(csv_row.get("video_posters"))
                video_active_values = split_aligned_files(
                    csv_row.get("video_is_active")
                )
                video_sort_values = split_aligned_files(
                    csv_row.get("video_sort_order")
                )
                video_is_active = []
                for index in range(len(video_files)):
                    if index < len(video_active_values):
                        video_is_active.append(
                            parse_bool(
                                video_active_values[index],
                                "video_is_active",
                                row_number,
                            )
                        )
                    else:
                        video_is_active.append(True)

                video_sort_order = []
                for index in range(len(video_files)):
                    if index < len(video_sort_values):
                        try:
                            video_sort_order.append(
                                max(0, int(video_sort_values[index]))
                            )
                        except (TypeError, ValueError) as exc:
                            raise BulkImportError(
                                f"CSV row {row_number}: "
                                "video_sort_order values must be integers."
                            ) from exc
                    else:
                        video_sort_order.append(index + 1)

                for image_name in image_files:
                    entry_name = file_map.get("images/" + PurePosixPath(image_name).name)
                    if not entry_name:
                        raise BulkImportError(
                            f"CSV row {row_number}: missing image '{image_name}'."
                        )
                    validate_image_bytes(
                        PurePosixPath(image_name).name,
                        archive.read(entry_name),
                    )

                if len(video_posters) > len(video_files):
                    preview.errors.append(
                        f"CSV row {row_number}: poster count exceeds video count."
                    )
                    continue
                for index, video_name in enumerate(video_files):
                    entry_name = file_map.get("videos/" + PurePosixPath(video_name).name)
                    if not entry_name:
                        raise BulkImportError(
                            f"CSV row {row_number}: missing video '{video_name}'."
                        )
                    validate_video_bytes(
                        PurePosixPath(video_name).name,
                        archive.read(entry_name),
                    )
                    if index < len(video_posters):
                        poster_name = video_posters[index]
                        poster_entry = file_map.get(
                            "posters/" + PurePosixPath(poster_name).name
                        )
                        if not poster_entry:
                            raise BulkImportError(
                                f"CSV row {row_number}: missing poster '{poster_name}'."
                            )
                        validate_image_bytes(
                            PurePosixPath(poster_name).name,
                            archive.read(poster_entry),
                        )

                category = category_by_name_or_slug(category_name)
                if category:
                    category_exists = True
                else:
                    category_exists = False
                    if category_name not in preview.missing_categories:
                        preview.missing_categories.append(category_name)

                row = ImportRow(
                    row_number=row_number,
                    title=title,
                    sku=sku,
                    category_name=category_name,
                    moq=str(csv_row.get("moq") or "").strip(),
                    badge=badge or "",
                    short_description=str(
                        csv_row.get("short_description") or ""
                    ).strip(),
                    is_featured=parse_bool(
                        csv_row.get("is_featured"),
                        "is_featured",
                        row_number,
                    ),
                    is_active=parse_bool(
                        csv_row.get("is_active"),
                        "is_active",
                        row_number,
                    ),
                    image_files=image_files,
                    specifications=parse_specifications(
                        csv_row.get("specifications"),
                        row_number,
                    ),
                    video_files=video_files,
                    video_titles=video_titles,
                    video_posters=video_posters,
                    video_is_active=video_is_active,
                    video_sort_order=video_sort_order,
                    generated_sku=generated_sku,
                    category_exists=category_exists,
                )
                preview.rows.append(row)
                preview.image_count += len(image_files)
                preview.video_count += len(video_files)
            except BulkImportError as exc:
                preview.errors.append(str(exc))

        if not preview.rows and not preview.errors:
            preview.errors.append("products.csv contains no product rows.")
        return preview
    finally:
        archive.close()


@transaction.atomic
def execute_import(zip_path):
    archive = open_safe_zip(zip_path)
    created_files = []
    try:
        preview = preview_import(zip_path)
        if preview.errors:
            raise BulkImportError("\n".join(preview.errors))

        next_category_order = (
            Category.objects.aggregate(
                highest=Max("display_order")
            )["highest"]
            or 0
        ) + 1

        category_cache = {}
        for row in preview.rows:
            category = category_by_name_or_slug(row.category_name)
            if category is None:
                category = Category.objects.create(
                    name=row.category_name,
                    display_order=next_category_order,
                    is_active=True,
                )
                next_category_order += 1
            category_cache[row.category_name] = category

        occupied_skus = set(
            Product.objects.filter(sku__in=[row.sku for row in preview.rows])
            .values_list("sku", flat=True)
        )
        if occupied_skus:
            raise BulkImportError(
                "SKU conflict detected during import: "
                + ", ".join(sorted(occupied_skus))
            )

        occupied_titles = set()
        file_map = build_file_map(archive)

        for row in preview.rows:
            if row.sku in occupied_titles:
                raise BulkImportError(f"Duplicate SKU: {row.sku}")
            occupied_titles.add(row.sku)

            product = Product.objects.create(
                title=row.title,
                slug=unique_product_slug(row.title),
                sku=row.sku,
                category=category_cache[row.category_name],
                moq=row.moq,
                badge=row.badge or None,
                short_description=row.short_description,
                is_featured=row.is_featured,
                is_active=row.is_active,
            )

            for index, image_name in enumerate(row.image_files):
                entry_name = file_map.get(
                    "images/" + PurePosixPath(image_name).name
                )
                if not entry_name:
                    raise BulkImportError(f"Missing image: {image_name}")
                data = archive.read(entry_name)
                clean_name = PurePosixPath(image_name).name
                validate_image_bytes(clean_name, data)
                product_image = ProductImage(
                    product=product,
                    alt_text=f"{row.title} - View {index + 1}",
                    sort_order=index,
                )
                product_image.image.save(
                    clean_name,
                    SimpleUploadedFile(
                        clean_name,
                        data,
                        content_type=mimetypes.guess_type(clean_name)[0]
                        or "application/octet-stream",
                    ),
                    save=True,
                )
                created_files.append(product_image.image)

            for index, (name, value) in enumerate(
                row.specifications.items()
            ):
                ProductSpecification.objects.create(
                    product=product,
                    name=name,
                    value=value,
                    sort_order=index,
                )

            for index, video_name in enumerate(row.video_files):
                entry_name = file_map.get(
                    "videos/" + PurePosixPath(video_name).name
                )
                if not entry_name:
                    raise BulkImportError(f"Missing video: {video_name}")
                data = archive.read(entry_name)
                clean_name = PurePosixPath(video_name).name
                validate_video_bytes(clean_name, data)

                title = (
                    row.video_titles[index]
                    if index < len(row.video_titles)
                    else ""
                )
                video = ProductVideo(
                    product=product,
                    title=title or None,
                    sort_order=(
                        row.video_sort_order[index]
                        if index < len(row.video_sort_order)
                        else index + 1
                    ),
                    is_active=(
                        row.video_is_active[index]
                        if index < len(row.video_is_active)
                        else True
                    ),
                )
                video.file.save(
                    clean_name,
                    SimpleUploadedFile(
                        clean_name,
                        data,
                        content_type=mimetypes.guess_type(clean_name)[0]
                        or "application/octet-stream",
                    ),
                    save=True,
                )
                created_files.append(video.file)

                if index < len(row.video_posters):
                    poster_name = row.video_posters[index]
                    poster_entry = file_map.get(
                        "posters/" + PurePosixPath(poster_name).name
                    )
                    if not poster_entry:
                        raise BulkImportError(
                            f"Missing poster: {poster_name}"
                        )
                    poster_data = archive.read(poster_entry)
                    clean_poster_name = PurePosixPath(poster_name).name
                    validate_image_bytes(clean_poster_name, poster_data)
                    video.poster.save(
                        clean_poster_name,
                        SimpleUploadedFile(
                            clean_poster_name,
                            poster_data,
                            content_type=mimetypes.guess_type(
                                clean_poster_name
                            )[0]
                            or "application/octet-stream",
                        ),
                        save=True,
                    )
                    created_files.append(video.poster)

        return len(preview.rows)
    except Exception:
        for file_field in created_files:
            if file_field:
                file_field.delete(save=False)
        raise
    finally:
        archive.close()
