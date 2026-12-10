from django.urls import include, path
from django.views.decorators.cache import never_cache
from django.views.i18n import JavaScriptCatalog

urlpatterns = [
    path('i18n/', include('django.conf.urls.i18n')),
    path('jsi18n/', never_cache(JavaScriptCatalog.as_view()), name='javascript-catalog'),
    path('manage/', include('diary.management_urls')),
    path('', include('diary.urls')),  # Передаём оставшиеся пути маршрутизатору приложения.
]
