from django.urls import path

from wallet.api.delivery_fee_settings_views import (
    DeliveryFeeBillingPreviewView,
    DeliveryFeePricingTierDetailView,
    DeliveryFeePricingTierListCreateView,
    DeliveryFeeSettingsView,
)
from wallet.api.delivery_fee_views import (
    DeliveryFeeLifetimeReportView,
    DeliveryFeeMonthlyCustomersView,
    DeliveryFeeMonthlyReportView,
    DeliveryFeePaymentListView,
)

app_name = 'web_delivery_fees'

urlpatterns = [
    path('settings/', DeliveryFeeSettingsView.as_view(), name='settings'),
    path(
        'settings/tiers/',
        DeliveryFeePricingTierListCreateView.as_view(),
        name='settings-tiers',
    ),
    path(
        'settings/tiers/<int:tier_id>/',
        DeliveryFeePricingTierDetailView.as_view(),
        name='settings-tier-detail',
    ),
    path(
        'billing-preview/',
        DeliveryFeeBillingPreviewView.as_view(),
        name='billing-preview',
    ),
    path('payments/', DeliveryFeePaymentListView.as_view(), name='payment-list'),
    path(
        'reports/monthly/',
        DeliveryFeeMonthlyReportView.as_view(),
        name='report-monthly',
    ),
    path(
        'reports/monthly/customers/',
        DeliveryFeeMonthlyCustomersView.as_view(),
        name='report-monthly-customers',
    ),
    path(
        'reports/lifetime/',
        DeliveryFeeLifetimeReportView.as_view(),
        name='report-lifetime',
    ),
]
