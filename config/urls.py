from django.urls import include, path

urlpatterns = [
    path('manage/', include('diary.management_urls')),
    path('', include('diary.urls')),  # Передаём оставшиеся пути маршрутизатору приложения.
]
