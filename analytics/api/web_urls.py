from django.urls import path

from analytics.api.web_views import (
    AdminAnalyticsEngagementView,
    AdminAnalyticsExplorerView,
    AdminAnalyticsExportView,
    AdminAnalyticsFeaturesView,
    AdminAnalyticsFunnelView,
    AdminAnalyticsInstallationsView,
    AdminAnalyticsOverviewView,
    AdminAnalyticsPackagesView,
    AdminAnalyticsPlatformView,
    AdminAnalyticsRegistrationView,
    AdminAnalyticsRetentionView,
    AdminAnalyticsScreensView,
    AdminCustomerProductInstallationsView,
    AdminCustomerProductSummaryView,
    AdminCustomerProductTimelineView,
)

app_name = 'web_analytics'

urlpatterns = [
    path('overview/', AdminAnalyticsOverviewView.as_view(), name='overview'),
    path('registration/', AdminAnalyticsRegistrationView.as_view(), name='registration'),
    path('platform/', AdminAnalyticsPlatformView.as_view(), name='platform'),
    path('installations/', AdminAnalyticsInstallationsView.as_view(), name='installations'),
    path('engagement/', AdminAnalyticsEngagementView.as_view(), name='engagement'),
    path('features/', AdminAnalyticsFeaturesView.as_view(), name='features'),
    path('funnel/', AdminAnalyticsFunnelView.as_view(), name='funnel'),
    path('retention/', AdminAnalyticsRetentionView.as_view(), name='retention'),
    path('explorer/', AdminAnalyticsExplorerView.as_view(), name='explorer'),
    path('packages/', AdminAnalyticsPackagesView.as_view(), name='packages'),
    path('screens/', AdminAnalyticsScreensView.as_view(), name='screens'),
    path('export/', AdminAnalyticsExportView.as_view(), name='export'),
    path(
        'customers/<uuid:public_id>/summary/',
        AdminCustomerProductSummaryView.as_view(),
        name='customer-summary',
    ),
    path(
        'customers/<uuid:public_id>/installations/',
        AdminCustomerProductInstallationsView.as_view(),
        name='customer-installations',
    ),
    path(
        'customers/<uuid:public_id>/timeline/',
        AdminCustomerProductTimelineView.as_view(),
        name='customer-timeline',
    ),
]
