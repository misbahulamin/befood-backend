from django.urls import path

from support.api.views import (
    CustomerFaqReplyCreateView,
    CustomerInboxView,
    CustomerMessageCreateView,
    CustomerUnreadSummaryView,
)

app_name = 'support'

urlpatterns = [
    path('inbox/', CustomerInboxView.as_view(), name='customer-inbox'),
    path('unread/', CustomerUnreadSummaryView.as_view(), name='customer-unread'),
    path('messages/', CustomerMessageCreateView.as_view(), name='customer-messages'),
    path('faq-replies/', CustomerFaqReplyCreateView.as_view(), name='customer-faq-replies'),
]