import django_filters
from django.db.models import Q

from policies.models import PolicyItem, PolicyType


class PolicyTypeFilter(django_filters.FilterSet):
    is_active = django_filters.BooleanFilter()
    search = django_filters.CharFilter(method='filter_search')

    class Meta:
        model = PolicyType
        fields = ['is_active', 'search']

    def filter_search(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(slug__icontains=value)
        )


class PolicyItemFilter(django_filters.FilterSet):
    is_published = django_filters.BooleanFilter()
    type_public_id = django_filters.UUIDFilter(field_name='type__public_id')
    search = django_filters.CharFilter(method='filter_search')

    class Meta:
        model = PolicyItem
        fields = ['is_published', 'type_public_id', 'search']

    def filter_search(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            Q(title__icontains=value) | Q(content__icontains=value)
        )
