from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    PolicyItemViewSet,
    PolicyTypeViewSet,
    PublicPolicyCatalogViewSet,
)

app_name = 'policies'

router = DefaultRouter()
# Register named prefixes first so they are never treated as a public_id.
router.register('public', PublicPolicyCatalogViewSet, basename='public')
router.register('types', PolicyTypeViewSet, basename='types')
router.register('items', PolicyItemViewSet, basename='items')

urlpatterns = [
    path('', include(router.urls)),
]
