from django.contrib.admin.apps import AdminConfig


class MovieSwipeAdminConfig(AdminConfig):
    default_site = "cinema.admin_site.MovieSwipeAdminSite"
