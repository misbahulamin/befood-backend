from django.db.models import Count
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import filters, mixins, status, viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from user_management.api.permissions import IsVerifiedAdmin

from policies.filters import PolicyItemFilter, PolicyTypeFilter
from policies.models import PolicyItem, PolicyType
from policies.services import (
    PolicyTypeDeleteError,
    delete_policy_type,
    get_public_policy_catalog,
)

from .serializers import (
    PolicyItemAdminSerializer,
    PolicyTypeAdminSerializer,
    PublicPolicyTypeSerializer,
)


class AdminPolicyPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


@extend_schema_view(
    list=extend_schema(
        tags=['Public Policies'],
        summary='List public Terms & Policy catalog',
        description=(
            'Unauthenticated. Returns active Policy Types that have at least one '
            'published item. Each type nests only published items and includes '
            'slug for deep links. Ordered by sort_order ascending.'
        ),
        responses={200: PublicPolicyTypeSerializer(many=True)},
    ),
)
class PublicPolicyCatalogViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Public nested Terms & Policy catalog for website and mobile."""

    serializer_class = PublicPolicyTypeSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    pagination_class = None
    http_method_names = ['get', 'head', 'options']

    def get_queryset(self):
        return get_public_policy_catalog()


@extend_schema_view(
    list=extend_schema(
        tags=['Admin Policy Types'],
        summary='List Policy Types',
        description=(
            'Verified admin only. Returns all Policy Types including inactive. '
            'Filter by is_active or search name/slug.'
        ),
        parameters=[
            OpenApiParameter(
                name='is_active',
                type=bool,
                location=OpenApiParameter.QUERY,
                description='Filter by is_active.',
            ),
            OpenApiParameter(
                name='search',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Case-insensitive search on name and slug.',
            ),
            OpenApiParameter(
                name='page',
                type=int,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name='page_size',
                type=int,
                location=OpenApiParameter.QUERY,
                description='Page size (default 50, max 200).',
            ),
            OpenApiParameter(
                name='ordering',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Order by sort_order, name, created_at, updated_at.',
            ),
        ],
        responses={200: PolicyTypeAdminSerializer(many=True)},
    ),
    retrieve=extend_schema(
        tags=['Admin Policy Types'],
        summary='Retrieve Policy Type',
        responses={200: PolicyTypeAdminSerializer},
    ),
    create=extend_schema(
        tags=['Admin Policy Types'],
        summary='Create Policy Type',
        request=PolicyTypeAdminSerializer,
        responses={201: PolicyTypeAdminSerializer},
    ),
    partial_update=extend_schema(
        tags=['Admin Policy Types'],
        summary='Update Policy Type',
        request=PolicyTypeAdminSerializer,
        responses={200: PolicyTypeAdminSerializer},
    ),
    destroy=extend_schema(
        tags=['Admin Policy Types'],
        summary='Delete Policy Type',
        description='Hard-deletes the type. Rejected with 409 if items still exist.',
        responses={
            204: None,
            409: {'description': 'Type still has items.'},
        },
    ),
)
class PolicyTypeViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Verified-admin CRUD for Policy Types."""

    serializer_class = PolicyTypeAdminSerializer
    permission_classes = [IsVerifiedAdmin]
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = PolicyTypeFilter
    ordering_fields = ['sort_order', 'name', 'created_at', 'updated_at']
    ordering = ['sort_order', 'created_at']
    pagination_class = AdminPolicyPagination
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def get_queryset(self):
        return PolicyType.objects.annotate(item_count=Count('items'))

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            delete_policy_type(instance)
        except PolicyTypeDeleteError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    list=extend_schema(
        tags=['Admin Policy Items'],
        summary='List Policy Items',
        description=(
            'Verified admin only. Returns published and unpublished items. '
            'Filter by type_public_id, is_published, or search title/content.'
        ),
        parameters=[
            OpenApiParameter(
                name='type_public_id',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Filter by parent Policy Type public_id (UUID).',
            ),
            OpenApiParameter(
                name='is_published',
                type=bool,
                location=OpenApiParameter.QUERY,
                description='Filter by publish flag.',
            ),
            OpenApiParameter(
                name='search',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Case-insensitive search across title and content.',
            ),
            OpenApiParameter(
                name='page',
                type=int,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name='page_size',
                type=int,
                location=OpenApiParameter.QUERY,
                description='Page size (default 50, max 200).',
            ),
            OpenApiParameter(
                name='ordering',
                type=str,
                location=OpenApiParameter.QUERY,
                description='Order by sort_order, created_at, updated_at.',
            ),
        ],
        responses={200: PolicyItemAdminSerializer(many=True)},
    ),
    retrieve=extend_schema(
        tags=['Admin Policy Items'],
        summary='Retrieve Policy Item',
        responses={200: PolicyItemAdminSerializer},
    ),
    create=extend_schema(
        tags=['Admin Policy Items'],
        summary='Create Policy Item',
        request=PolicyItemAdminSerializer,
        responses={201: PolicyItemAdminSerializer},
    ),
    partial_update=extend_schema(
        tags=['Admin Policy Items'],
        summary='Update Policy Item',
        request=PolicyItemAdminSerializer,
        responses={200: PolicyItemAdminSerializer},
    ),
    destroy=extend_schema(
        tags=['Admin Policy Items'],
        summary='Delete Policy Item',
    ),
)
class PolicyItemViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Verified-admin CRUD for Policy Items."""

    queryset = PolicyItem.objects.select_related(
        'type',
        'created_by',
        'updated_by',
    ).all()
    serializer_class = PolicyItemAdminSerializer
    permission_classes = [IsVerifiedAdmin]
    lookup_field = 'public_id'
    lookup_url_kwarg = 'public_id'
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = PolicyItemFilter
    ordering_fields = ['sort_order', 'created_at', 'updated_at']
    ordering = ['sort_order', 'created_at']
    pagination_class = AdminPolicyPagination
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
