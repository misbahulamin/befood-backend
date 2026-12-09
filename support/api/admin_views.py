from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from support.api.serializers import (
    AdminConversationDetailSerializer,
    AdminConversationListSerializer,
    AdminReplySerializer,
    AdminStartConversationResponseSerializer,
    AdminStartConversationSerializer,
    AdminStatusSerializer,
    SupportAutoReplySettingsSerializer,
    SupportMessageSerializer,
)
from support.models import SupportMessage
from support.services.auto_reply_settings import (
    get_auto_reply_settings,
    serialize_auto_reply_settings,
    update_auto_reply_settings,
)
from support.services.conversations import (
    apply_admin_conversation_filters,
    admin_conversations_queryset,
    get_customer_by_public_id,
    get_or_create_conversation,
    reopen_if_terminal,
    update_conversation_status,
)
from support.services.idempotency import IdempotencyConflictError
from support.services.messages import EmptyMessageError, mark_read_by_admin, post_message
from support.services.notifications import schedule_offline_notifications
from user_management.api.permissions import IsVerifiedAdmin


class AdminSupportAutoReplySettingsView(APIView):
    permission_classes = [IsVerifiedAdmin]

    @extend_schema(
        summary='Get Support Auto Reply settings',
        tags=['Admin Support'],
        responses={200: SupportAutoReplySettingsSerializer},
    )
    def get(self, request):
        settings_obj = get_auto_reply_settings()
        return Response(serialize_auto_reply_settings(settings_obj))

    @extend_schema(
        summary='Update Support Auto Reply settings',
        tags=['Admin Support'],
        request=SupportAutoReplySettingsSerializer,
        responses={200: SupportAutoReplySettingsSerializer},
    )
    def patch(self, request):
        serializer = SupportAutoReplySettingsSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            settings_obj = update_auto_reply_settings(
                is_enabled=serializer.validated_data.get('is_enabled'),
                open_time=serializer.validated_data.get('open_time'),
                close_time=serializer.validated_data.get('close_time'),
                delay_minutes=serializer.validated_data.get('delay_minutes'),
                during_hours_template=serializer.validated_data.get(
                    'during_hours_template'
                ),
                outside_hours_template=serializer.validated_data.get(
                    'outside_hours_template'
                ),
            )
        except DjangoValidationError as exc:
            if hasattr(exc, 'message_dict'):
                raise ValidationError(exc.message_dict) from exc
            raise ValidationError({'detail': list(exc.messages)}) from exc
        return Response(serialize_auto_reply_settings(settings_obj))


class AdminSupportPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


class AdminSupportMessagePagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 100


@extend_schema_view(
    list=extend_schema(
        summary='List support conversations',
        parameters=[
            OpenApiParameter('status', str, required=False),
            OpenApiParameter('has_unread', bool, required=False),
            OpenApiParameter(
                'include_empty',
                bool,
                required=False,
                description=(
                    'When true, include conversations with no messages '
                    '(null last_message_at). Default false.'
                ),
            ),
            OpenApiParameter('q', str, required=False),
            OpenApiParameter('page', int, required=False),
            OpenApiParameter('page_size', int, required=False),
        ],
        tags=['Admin Support'],
    ),
    retrieve=extend_schema(summary='Support conversation detail', tags=['Admin Support']),
)
class AdminSupportConversationViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsVerifiedAdmin]
    pagination_class = AdminSupportPagination
    lookup_field = 'public_id'
    serializer_class = AdminConversationListSerializer

    def get_queryset(self):
        qs = admin_conversations_queryset()
        params = self.request.query_params
        status_value = params.get('status') or None
        q = params.get('q') or None
        has_unread_raw = params.get('has_unread')
        has_unread = None
        if has_unread_raw is not None:
            normalized = str(has_unread_raw).strip().lower()
            if normalized in ('1', 'true', 'yes'):
                has_unread = True
            elif normalized in ('0', 'false', 'no'):
                has_unread = False
            else:
                from rest_framework.exceptions import ValidationError

                raise ValidationError({'has_unread': ['Must be true or false.']})
        include_empty_raw = params.get('include_empty')
        include_empty = False
        if include_empty_raw is not None:
            normalized_empty = str(include_empty_raw).strip().lower()
            if normalized_empty in ('1', 'true', 'yes'):
                include_empty = True
            elif normalized_empty in ('0', 'false', 'no'):
                include_empty = False
            else:
                from rest_framework.exceptions import ValidationError

                raise ValidationError({'include_empty': ['Must be true or false.']})
        if status_value and status_value not in ('open', 'closed', 'archived'):
            from rest_framework.exceptions import ValidationError

            raise ValidationError({'status': ['Invalid status.']})
        unknown = set(params.keys()) - {
            'status',
            'has_unread',
            'include_empty',
            'q',
            'page',
            'page_size',
        }
        if unknown:
            from rest_framework.exceptions import ValidationError

            raise ValidationError({'detail': f'Unsupported filters: {sorted(unknown)}'})
        return apply_admin_conversation_filters(
            qs,
            status=status_value,
            has_unread=has_unread,
            q=q,
            include_empty=include_empty,
        )

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return AdminConversationDetailSerializer
        return AdminConversationListSerializer

    def retrieve(self, request, *args, **kwargs):
        conversation = self.get_object()
        mark_read_by_admin(conversation)
        messages_qs = (
            SupportMessage.objects.filter(conversation=conversation)
            .select_related('faq_question')
            .order_by('created_at', 'id')
        )
        paginator = AdminSupportMessagePagination()
        page = paginator.paginate_queryset(messages_qs, request, view=self)
        return Response(
            {
                'conversation': AdminConversationDetailSerializer(conversation).data,
                'messages': SupportMessageSerializer(page, many=True).data,
                'pagination': {
                    'count': paginator.page.paginator.count,
                    'next': paginator.get_next_link(),
                    'previous': paginator.get_previous_link(),
                    'page_size': paginator.get_page_size(request),
                },
            }
        )

    @extend_schema(
        summary='Start or resume a customer support conversation',
        description=(
            'Verified admins start the single support thread for a customer '
            'selected by customer_public_id. Reuses an existing conversation. '
            'An optional non-empty message is stored as an admin message through '
            'the shared message pipeline. Closed or archived threads are reopened. '
            '201 when a new conversation is created; 200 when an existing one is reused.'
        ),
        request=AdminStartConversationSerializer,
        responses={
            201: AdminStartConversationResponseSerializer,
            200: AdminStartConversationResponseSerializer,
        },
        tags=['Admin Support'],
    )
    @action(detail=False, methods=['post'], url_path='start')
    def start(self, request):
        serializer = AdminStartConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        customer = get_customer_by_public_id(serializer.validated_data['customer_public_id'])
        if customer is None:
            raise NotFound('Customer not found.')

        conversation, created = get_or_create_conversation(customer)
        conversation = reopen_if_terminal(conversation)

        message = None
        text = serializer.validated_data.get('message')
        if text:
            key = request.headers.get('Idempotency-Key') or request.META.get(
                'HTTP_IDEMPOTENCY_KEY'
            )
            try:
                message = post_message(
                    conversation=conversation,
                    sender_type=SupportMessage.SenderType.ADMIN,
                    sender_user=request.user,
                    body=text,
                    idempotency_key=key,
                )
            except EmptyMessageError as exc:
                return Response({'message': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
            except IdempotencyConflictError as exc:
                return Response({'message': [str(exc)]}, status=status.HTTP_409_CONFLICT)
            if not getattr(message, 'idempotent_replay', False):
                schedule_offline_notifications(message)

        conversation = (
            admin_conversations_queryset().filter(pk=conversation.pk).first() or conversation
        )
        payload = {
            'conversation': AdminConversationDetailSerializer(
                conversation,
                context={'request': request},
            ).data,
            'message': SupportMessageSerializer(message).data if message is not None else None,
            'created': created,
        }
        http_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(payload, status=http_status)

    @extend_schema(
        summary='Admin reply to conversation',
        request=AdminReplySerializer,
        responses={201: SupportMessageSerializer},
        tags=['Admin Support'],
    )
    @action(detail=True, methods=['post'], url_path='reply')
    def reply(self, request, public_id=None):
        conversation = self.get_object()
        serializer = AdminReplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = request.headers.get('Idempotency-Key') or request.META.get('HTTP_IDEMPOTENCY_KEY')
        try:
            message = post_message(
                conversation=conversation,
                sender_type=SupportMessage.SenderType.ADMIN,
                sender_user=request.user,
                body=serializer.validated_data['message'],
                idempotency_key=key,
            )
        except EmptyMessageError as exc:
            return Response({'message': [str(exc)]}, status=status.HTTP_400_BAD_REQUEST)
        except IdempotencyConflictError as exc:
            return Response({'message': [str(exc)]}, status=status.HTTP_409_CONFLICT)
        replay = getattr(message, 'idempotent_replay', False)
        if not replay:
            schedule_offline_notifications(message)
        http_status = status.HTTP_200_OK if replay else status.HTTP_201_CREATED
        return Response(SupportMessageSerializer(message).data, status=http_status)

    @extend_schema(
        summary='Update conversation status',
        request=AdminStatusSerializer,
        responses={200: AdminConversationDetailSerializer},
        tags=['Admin Support'],
    )
    @action(detail=True, methods=['patch'], url_path='status')
    def set_status(self, request, public_id=None):
        conversation = self.get_object()
        serializer = AdminStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = update_conversation_status(
            conversation,
            status=serializer.validated_data['status'],
        )
        return Response(AdminConversationDetailSerializer(conversation).data)
