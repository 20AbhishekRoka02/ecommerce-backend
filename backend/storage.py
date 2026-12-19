from storages.backends.s3 import S3Storage


class BucketMediaStorage(S3Storage):
    """Stores files in the bucket but exposes them under MEDIA_URL,
    since Railway buckets are private and Django proxies reads."""

    def url(self, name, parameters=None, expire=None, http_method=None):
        from django.conf import settings
        return settings.MEDIA_URL + name.lstrip('/')
