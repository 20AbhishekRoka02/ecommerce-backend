"""
URL configuration for backend project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import mimetypes
import os
import posixpath

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve


def serve_media(request, path):
    if not os.environ.get('BUCKET'):
        return serve(request, path, document_root=settings.MEDIA_ROOT)
    name = posixpath.normpath(path).lstrip('/')
    if name.startswith('..') or not default_storage.exists(name):
        raise Http404
    content_type = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    return FileResponse(default_storage.open(name, 'rb'), content_type=content_type)


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/shop/', include("shop.urls")),
    re_path(r'^media/(?P<path>.+)$', serve_media),
]
