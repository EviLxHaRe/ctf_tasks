from django.urls import path
from . import views

urlpatterns = [
    path("", views.catalog, name="catalog"),
    path("login/", views.account, name="login"),
    path("register/", views.account, {"signup": True}, name="signup"),
    path("logout/", views.signout, name="logout"),
    path("read/", views.reader, name="reader"),
    path("read/<slug:slug>/", views.previous_reader),
    path("assets/<slug:name>.webp", views.cover, name="cover"),
    path("api/catalog/", views.api_catalog, name="api-catalog"),
    path("assets/archive.css", views.stylesheet, name="stylesheet"),
]
