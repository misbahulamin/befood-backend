from django.urls import include, path
from rest_framework.routers import DefaultRouter

from wallet.api.web_views import AdminFundingRequestViewSet
from wallet.api.withdrawal_views import AdminWithdrawalSettingsView

app_name = 'web_wallet_funding'

router = DefaultRouter()
router.register('requests', AdminFundingRequestViewSet, basename='funding-request')

urlpatterns = [
    path(
        'withdrawal-settings/',
        AdminWithdrawalSettingsView.as_view(),
        name='withdrawal-settings',
    ),
    path('', include(router.urls)),
]
