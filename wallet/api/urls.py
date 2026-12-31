from django.urls import include, path, re_path
from rest_framework.routers import DefaultRouter

from wallet.api.withdrawal_views import (
    WalletWithdrawalMethodsView,
    WalletWithdrawPreviewView,
)

from wallet.api.sslcommerz_views import (
    SslcommerzCallbackView,
    SslcommerzConfigView,
    SslcommerzIpnView,
    SslcommerzSessionCreateView,
    SslcommerzSessionDetailView,
)

from .views import (
    WalletDetailView,
    WalletRechargeView,
    WalletTransactionViewSet,
    WalletWithdrawView,
)

app_name = 'wallet'

router = DefaultRouter()
router.register('transactions', WalletTransactionViewSet, basename='wallet-transaction')

# Frontend POSTs may omit trailing slash; APPEND_SLASH cannot safely redirect POST.
recharge = WalletRechargeView.as_view()
withdraw = WalletWithdrawView.as_view()
withdraw_preview = WalletWithdrawPreviewView.as_view()

urlpatterns = [
    path('', WalletDetailView.as_view(), name='wallet-detail'),
    path('recharge/', recharge, name='wallet-recharge'),
    path(
        'recharge/sslcommerz/',
        SslcommerzConfigView.as_view(),
        name='wallet-sslcommerz-config',
    ),
    path(
        'recharge/sslcommerz/sessions/',
        SslcommerzSessionCreateView.as_view(),
        name='wallet-sslcommerz-session-create',
    ),
    path(
        'recharge/sslcommerz/sessions/<uuid:public_id>/',
        SslcommerzSessionDetailView.as_view(),
        name='wallet-sslcommerz-session-detail',
    ),
    path(
        'recharge/sslcommerz/ipn/',
        SslcommerzIpnView.as_view(),
        name='wallet-sslcommerz-ipn',
    ),
    re_path(
        r'^recharge/sslcommerz/callback/(?P<outcome>success|fail|cancel)/$',
        SslcommerzCallbackView.as_view(),
        name='wallet-sslcommerz-callback',
    ),
    path('withdraw/', withdraw, name='wallet-withdraw'),
    path('withdraw/preview/', withdraw_preview, name='wallet-withdraw-preview'),
    path(
        'withdrawal-methods/',
        WalletWithdrawalMethodsView.as_view(),
        name='wallet-withdrawal-methods',
    ),
    re_path(r'^recharge$', recharge, name='wallet-recharge-noslash'),
    re_path(r'^withdraw$', withdraw, name='wallet-withdraw-noslash'),
    re_path(
        r'^withdraw/preview$',
        withdraw_preview,
        name='wallet-withdraw-preview-noslash',
    ),
    path('', include(router.urls)),
]
