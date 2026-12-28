"""Customer CRM nested product-analytics routes under /api/v1/web/customers/."""

from django.urls import path

from analytics.api.web_views import (
    AdminCustomerProductInstallationsView,
    AdminCustomerProductSummaryView,
    AdminCustomerProductTimelineView,
)

app_name = 'web_customer_product_analytics'

urlpatterns = [
    path(
        '<uuid:public_id>/product-analytics/summary/',
        AdminCustomerProductSummaryView.as_view(),
        name='summary',
    ),
    path(
        '<uuid:public_id>/product-analytics/installations/',
        AdminCustomerProductInstallationsView.as_view(),
        name='installations',
    ),
    path(
        '<uuid:public_id>/product-analytics/timeline/',
        AdminCustomerProductTimelineView.as_view(),
        name='timeline',
    ),
]
