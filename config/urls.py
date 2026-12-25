from django.contrib import admin
from django.urls import path
from django.views.generic import TemplateView

from cinema import views

urlpatterns = [
    path("telegram/", views.telegram_launch, name="telegram"),
    path("images/<str:size>/<str:filename>", views.artwork, name="artwork"),
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("about/", TemplateView.as_view(template_name="cinema/about.html"), name="about"),
    path("title/<int:pk>/", views.title_detail, name="title"),
    path("catalog/", views.catalog, name="catalog"),
    path("taste/", views.taste, name="taste"),
    path("watched/<int:pk>/", views.set_watched, name="watched"),
    path("list/", views.watchlist, name="list"),
    path("new/", views.setup, name="create"),
    path("new/<slug:mode>/", views.setup, name="setup"),
    path("r/<slug:code>/", views.room, name="room"),
    path("r/<slug:code>/status/", views.progress, name="progress"),
    path("r/<slug:code>/<slug:operation>/", views.action, name="action"),
]
