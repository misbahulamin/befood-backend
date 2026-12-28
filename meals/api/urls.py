from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .cycle_views import (
    ItemViewSet,
    MealCyclePlanLineViewSet,
    MealCyclePlanViewSet,
    MealCycleViewSet,
)
from .menu_schedule_views import (
    CustomerOrderMenuPreviewView,
    CustomerPackageMenuView,
    CustomerTodayMenuView,
    InstantMealListView,
    InstantMealSettingsView,
    MenuRevealSettingsView,
    MonthlyMenuScheduleViewSet,
    PublicPackageMenuView,
)
from .operational_cost_views import OperationalCostMonthViewSet
from .views import MealCategoryViewSet

app_name = 'meals'

router = DefaultRouter()
router.register('items', ItemViewSet, basename='items')
# Former name of `items`. Installed clients and open admin tabs still call it; do not remove.
router.register('ingredients', ItemViewSet, basename='ingredients')
router.register('cycles', MealCycleViewSet, basename='cycles')
router.register('cycle-plans', MealCyclePlanViewSet, basename='cycle-plans')
router.register('cycle-plan-lines', MealCyclePlanLineViewSet, basename='cycle-plan-lines')
router.register(
    'operational-cost-months',
    OperationalCostMonthViewSet,
    basename='operational-cost-months',
)
router.register('menu-schedules', MonthlyMenuScheduleViewSet, basename='menu-schedules')
router.register('', MealCategoryViewSet, basename='meals')

urlpatterns = [
    path('menu-reveal-settings/', MenuRevealSettingsView.as_view(), name='menu-reveal-settings'),
    path(
        'instant-meal-settings/',
        InstantMealSettingsView.as_view(),
        name='instant-meal-settings',
    ),
    path('instant-meals/', InstantMealListView.as_view(), name='instant-meals'),
    path('today-menu/', CustomerTodayMenuView.as_view(), name='today-menu'),
    path('my-package-menu/', CustomerPackageMenuView.as_view(), name='my-package-menu'),
    path('order-menu-preview/', CustomerOrderMenuPreviewView.as_view(), name='order-menu-preview'),
    path('public-package-menu/', PublicPackageMenuView.as_view(), name='public-package-menu'),
    path('', include(router.urls)),
]
