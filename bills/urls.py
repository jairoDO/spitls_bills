from django.urls import path

from . import views


urlpatterns = [
    path("", views.intake, name="intake"),
    path("sample/", views.sample, name="sample"),
    path("sample/reviewed/", views.reviewed_sample, name="reviewed_sample"),
    path("bills/<uuid:bill_id>/review/", views.review, name="review"),
    path("bills/<uuid:bill_id>/", views.detail, name="detail"),
]
