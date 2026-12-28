from django.urls import path

from analytics.api.views import AnalyticsEventBatchIngestView, AnalyticsEventIngestView

app_name = 'analytics'

urlpatterns = [
    path('events/', AnalyticsEventIngestView.as_view(), name='event-ingest'),
    path('events/batch/', AnalyticsEventBatchIngestView.as_view(), name='event-batch-ingest'),
]
