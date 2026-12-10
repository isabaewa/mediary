"""Маршруты собственного раздела управления сайтом."""

from django.urls import path

from . import management_views as views

app_name = 'management'

urlpatterns = [
    path('', views.index, name='index'),
    path('<str:section>/', views.record_list, name='list'),
    path('<str:section>/add/', views.record_edit, name='add'),
    path('<str:section>/<int:pk>/edit/', views.record_edit, name='edit'),
    path('<str:section>/<int:pk>/delete/', views.record_delete, name='delete'),
]
