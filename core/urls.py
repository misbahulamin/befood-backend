from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('user_management/', include('user_management.api.urls')),
    path('meals/', include('meals.api.urls')),
    path('orders/', include('orders.api.urls')),
    path('api/v1/subscription-plans/', include('orders.api.subscription_plan_urls')),
    path('api/v1/subscriptions/', include('orders.api.subscription_urls')),
    path('api/v1/guest-meals/', include('orders.api.guest_meal_urls')),
    path('api/v1/test-meals/', include('orders.api.test_meal_urls')),
    path('api/v1/web/orders/', include('orders.api.web_urls')),
    path('api/v1/web/subscription-plans/', include('orders.api.web_subscription_plan_urls')),
    path('api/v1/web/subscriptions/', include('orders.api.web_subscription_urls')),
    path('api/v1/web/customers/', include('user_management.api.web_urls')),
    path('api/v1/web/churn/', include('user_management.api.web_churn_urls')),
    path('api/v1/web/delivery-men/', include('user_management.api.web_deliveryman_urls')),
    path('api/v1/web/dashboard/', include('user_management.api.web_dashboard_urls')),
    path('notices/', include('notices.api.urls')),
    path('announcements/', include('announcements.api.urls')),
    path('sliders/', include('sliders.api.urls')),
    path('assets/', include('assets.api.urls')),
    path('wallet/', include('wallet.api.urls')),
    path('api/v1/web/wallet-funding/', include('wallet.api.web_urls')),
    path('api/v1/web/delivery-fees/', include('wallet.api.delivery_fee_urls')),
    path('faqs/', include('faqs.api.urls')),
    path('policies/', include('policies.api.urls')),
    path('delivery-schedules/', include('delivery_schedules.api.urls')),
    path('blogs/', include('blogs.api.urls')),
    path('onahar/', include('onahar.api.urls')),
    path('api/v1/web/onahar/', include('onahar.api.web_urls')),
    path('referrals/', include('referrals.api.urls')),
    path('api/v1/web/referrals/', include('referrals.api.web_urls')),
    path('api/v1/web/admin-wallet/', include('admin_wallet.api.web_urls')),
    path('api/v1/web/admin-profit/', include('admin_wallet.api.profit_urls')),
    path('api/v1/web/inventory/', include('inventory.api.web_urls')),
    path('api/v1/service-areas/', include('service_area.api.urls')),
    path('api/v1/web/service-areas/', include('service_area.api.web_urls')),
    path('api/v1/web/delivery-zones/', include('delivery_zones.api.web_urls')),
    path('api/v1/web/delivery-locations/', include('delivery_zones.api.location_urls')),
    path(
        'api/v1/web/delivery-sub-locations/',
        include('delivery_zones.api.sub_location_urls'),
    ),
    path('api/v1/search/', include('search.api.urls')),
    path('api/v1/web/search/', include('search.api.web_urls')),
    path('api/v1/analytics/', include('analytics.api.urls')),
    path('api/v1/web/analytics/', include('analytics.api.web_urls')),
    path(
        'api/v1/web/customers/',
        include('analytics.api.customer_web_urls'),
    ),
    path('api/v1/web/notifications/', include('notifications.api.web_urls')),
    path('notifications/', include('notifications.api.urls')),
    path('api/v1/support/', include('support.api.urls')),
    path('api/v1/web/support/', include('support.api.web_urls')),
    path('app-config/', include('app_config.api.urls')),
    path('api/v1/web/app-config/', include('app_config.api.web_urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
