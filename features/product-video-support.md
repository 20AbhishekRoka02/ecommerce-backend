# Product Video API Support

This document describes the product video support currently available in the
e-commerce API.

## Base URL

Local development:

```text
http://localhost:8000
```

## Seeded sample data

Load or refresh the sample catalog and media records:

```powershell
docker compose exec app python manage.py seed_sample_data
```

The dummy data covers these cases:

| Product | SKU | Video scenario |
|---|---|---|
| 24V 10A Industrial SMPS Switching Power Supply | `IR-SMPS-2410` | Two active ordered videos |
| 12V 20A DIN-Rail Regulated Power Module | `IR-PSU-1220` | One inactive video, filtered from public responses |
| STM32F4 ARM Cortex-M4 Development & IC Kit | `IR-MCU-407` | No videos |

Two generated media files are available in `media/products/videos/`:

- `smps-demo.mp4`: MP4/H264/AAC dummy video
- `smps-install.webm`: WebM/VP9/Opus dummy video

## Product fields

Every product returned by the catalog API contains a `videos` array.

```json
"videos": []
```

Each active video object has this shape:

```json
{
  "id": 1,
  "title": "SMPS product demonstration",
  "file_url": "http://localhost:8000/media/products/videos/smps-demo.mp4",
  "poster_url": "http://localhost:8000/media/products/2026/11/24v-10a-industrial-smps-switching-power-supply-1.png",
  "mime_type": "video/mp4",
  "sort_order": 1,
  "is_active": true
}
```

| Field | Type | Description |
|---|---|---|
| `id` | integer | ProductVideo database ID |
| `title` | string or `null` | Accessible label |
| `file_url` | string | Absolute browser-playable video URL |
| `poster_url` | string or `null` | Absolute poster URL |
| `mime_type` | string or `null` | Example: `video/mp4` or `video/webm` |
| `sort_order` | integer | Display order |
| `is_active` | boolean | Always `true` in public product responses |

## Product list

```text
GET /api/shop/product/
```

Example request:

```powershell
curl.exe http://localhost:8000/api/shop/product/
```

The response remains paginated and contains `count`, `next`, `previous`, and
`results` fields:

```json
{
  "count": 8,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "title": "24V 10A Industrial SMPS Switching Power Supply",
      "slug": "24v-10a-industrial-smps-switching-power-supply",
      "sku": "IR-SMPS-2410",
      "videos": [
        {
          "id": 1,
          "title": "SMPS product demonstration",
          "file_url": "http://localhost:8000/media/products/videos/smps-demo.mp4",
          "poster_url": "http://localhost:8000/media/products/2026/11/24v-10a-industrial-smps-switching-power-supply-1.png",
          "mime_type": "video/mp4",
          "sort_order": 1,
          "is_active": true
        },
        {
          "id": 2,
          "title": "SMPS installation guide",
          "file_url": "http://localhost:8000/media/products/videos/smps-install.webm",
          "poster_url": null,
          "mime_type": "video/webm",
          "sort_order": 2,
          "is_active": true
        }
      ]
    }
  ]
}
```

The example is abbreviated to highlight video behavior. The complete product
objects also continue to include `category`, `moq`, `badge`,
`short_description`, `specifications`, `images`, `is_featured`, and
`is_active`.

Videos are ordered by `sort_order`, with database ID as a tie-breaker.

## Positive scenario: Product has active videos

```text
GET /api/shop/product/1/
```

```json
{
  "id": 1,
  "title": "24V 10A Industrial SMPS Switching Power Supply",
  "sku": "IR-SMPS-2410",
  "videos": [
    {
      "id": 1,
      "title": "SMPS product demonstration",
      "file_url": "http://localhost:8000/media/products/videos/smps-demo.mp4",
      "poster_url": "http://localhost:8000/media/products/2026/11/24v-10a-industrial-smps-switching-power-supply-1.png",
      "mime_type": "video/mp4",
      "sort_order": 1,
      "is_active": true
    },
    {
      "id": 2,
      "title": "SMPS installation guide",
      "file_url": "http://localhost:8000/media/products/videos/smps-install.webm",
      "poster_url": null,
      "mime_type": "video/webm",
      "sort_order": 2,
      "is_active": true
    }
  ]
}
```

Frontend behavior:

- Use `videos[0].file_url` as the default video.
- Use `poster_url` when it is not `null`.
- Fall back to the first product image if `poster_url` is `null`.
- Re-sort locally by `sort_order` if needed.

## Inactive scenario: Public API filters inactive videos

Product 2 has an inactive video record:

```text
GET /api/shop/product/2/
```

```json
{
  "id": 2,
  "title": "12V 20A DIN-Rail Regulated Power Module",
  "sku": "IR-PSU-1220",
  "videos": []
}
```

Inactive records are not returned publicly. This is the same response shape as
a product with no videos.

## Negative scenario: Product has no videos

```text
GET /api/shop/product/3/
```

```json
{
  "id": 3,
  "title": "STM32F4 ARM Cortex-M4 Development & IC Kit",
  "sku": "IR-MCU-407",
  "videos": []
}
```

`videos` is always present and is an empty array, never `null`.

## Video media URLs

```text
HEAD /media/products/videos/smps-demo.mp4
HEAD /media/products/videos/smps-install.webm
```

Example MP4 response headers:

```text
HTTP/1.1 200 OK
Content-Type: video/mp4
Content-Length: 22382
```

Example WebM response headers:

```text
HTTP/1.1 200 OK
Content-Type: video/webm
Content-Length: 21391
```

The media route supports direct browser playback and range requests through
Django's `FileResponse` handling. Media URLs are absolute and generated using
the current API request host.

## Admin upload

Product videos can be created through Django admin:

```text
/admin/
```

Open **Shop > Products**, then use the **Product videos** inline. A video can
also be managed directly through **Shop > Product videos**.

Available fields:

- `product`
- `title`
- `file`
- `poster`
- `mime_type`
- `sort_order`
- `is_active`

## Validation

The backend:

- Accepts `.mp4` and `.webm` files.
- Rejects files larger than 50 MB.
- Rejects mismatched text/non-video content types.
- Allows an empty/null poster.
- Orders public videos by `sort_order` and ID.
- Excludes inactive videos.
- Deletes video and poster files on record deletion when storage permits.

The public API is currently read-only. Video upload, update, and delete
operations are managed through Django admin.

## Verification

Run the shop tests:

```powershell
docker compose exec app python manage.py test shop
```

Run migrations:

```powershell
docker compose exec app python manage.py migrate
```

At the time of this document, the shop suite contains 12 passing tests.
