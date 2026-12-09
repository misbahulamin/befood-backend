from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from support.api.serializers import (
    CustomerConversationSerializer,
    FaqReplyCreateSerializer,
    FaqReplyResponseSerializer,
    SupportMessageCreateSerializer,
    SupportMessageSerializer,
)
from support.models import SupportMessage
from support.services.conversations import get_or_create_conversation
from support.services.idempotency import IdempotencyConflictError
from support.services.messages import (
    EmptyMessageError,
    FaqQuestionUnavailableError,
    mark_read_by_customer,
    post_faq_selection,
    post_message,
)
from support.services.notifications import schedule_offline_notifications
from user_management.api.permissions import HasCustomerProfile


class CustomerUnreadSummarySerializer(serializers.Serializer):
    conversation_public_id = serializers.UUIDField()
    customer_unread_count = serializers.IntegerField()


def _idempotency_key(request) -> str | None:
    return request.headers.get('Idempotency-Key') or request.META.get('HTTP_IDEMPOTENCY_KEY')


def _post_support_message(*, conversation, sender_type, sender_user, body, idempotency_key):
    message = post_message(
        conversation=conversation,
        sender_type=sender_type,
        sender_user=sender_user,
        body=body,
        idempotency_key=idempotency_key,
    )
    replay = getattr(message, 'idempotent_replay', False)
    if not replay:
        schedule_offline_notifications(message)
    return message, replay


class SupportMessagePagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 100


class CustomerInboxView(APIView):
    permission_classes = [HasCustomerProfile]

    @extend_schema(
        summary='Customer support inbox',
        responses={200: CustomerConversationSerializer},
        parameters=[
            OpenApiParameter('page', int, required=False),
            OpenApiParameter('page_size', int, required=False),
        ],
        tags=['Support'],
    )
    def get(self, request):
        conversation, _created = get_or_create_conversation(request.user.customer_profile)
        mark_read_by_customer(conversation)
        messages_qs = (
            SupportMessage.objects.filter(conversation=conversation)
            .select_related('faq_question')
            .order_by('created_at', 'id')
        )
        paginator = SupportMessagePagination()
        page = paginator.paginate_queryset(messages_qs, request, view=self)
        return Response(
            {
                'conversation': CustomerConversationSerializer(conversation).data,
                'messages': SupportMessageSerializer(page, many=True).data,
                'pagination': {
                    'count': paginator.page.paginator.count,
                    'next': paginator.get_next_link(),
                    'previous': paginator.get_previous_link(),
                    'page_size': paginator.get_page_size(request),
                },
            }
        )


class CustomerMessageCreateView(APIView):
    permission_classes = [HasCustomerProfile]

    @extend_schema(
        summary='Send support message (REST fallback)',
        request=SupportMessageCreateSerializer,
        parameters=[
            OpenApiParameter(
                name='Idempotency-Key',
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description='Optional. Same key and body replays the original message.',
            ),
        ],
        responses={
            201: SupportMessageSerializer,
            200: SupportMessageSerializer,
            409: OpenApiResponse(description='Idempotency key reused with a different body'),
        },
        tags=['Support'],
    )
    def post(self, request):
        serializer = SupportMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation, _created = get_or_create_conversation(request.user.customer_profile)
        try:
            message, replay = _post_support_message(
                conversation=conversation,
                sender_type=SupportMessage.SenderType.CUSTOMER,
                sender_user=request.user,
                body=serializer.validated_data['message'],
                idempotency_key=_idempotency_key(request),
            )
        except EmptyMessageError as exc:
            return Response(
                {'message': [str(exc)]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except IdempotencyConflictError as exc:
            return Response(
                {'message': [str(exc)]},
                status=status.HTTP_409_CONFLICT,
            )
        http_status = status.HTTP_200_OK if replay else status.HTTP_201_CREATED
        return Response(SupportMessageSerializer(message).data, status=http_status)


class CustomerFaqReplyCreateView(APIView):
    """Select a published FAQ question; server snapshots Q+A into the caller's conversation."""

    permission_classes = [HasCustomerProfile]

    @extend_schema(
        summary='Post FAQ selection reply',
        request=FaqReplyCreateSerializer,
        responses={
            200: FaqReplyResponseSerializer,
            201: FaqReplyResponseSerializer,
            404: OpenApiResponse(description='FAQ question unavailable'),
            409: OpenApiResponse(
                description='client_request_id reused with a different question'
            ),
        },
        tags=['Support'],
    )
    def post(self, request):
        serializer = FaqReplyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation, _created = get_or_create_conversation(request.user.customer_profile)
        try:
            customer_message, reply_message = post_faq_selection(
                conversation=conversation,
                sender_user=request.user,
                faq_question_public_id=serializer.validated_data['faq_question_public_id'],
                client_request_id=serializer.validated_data['client_request_id'],
            )
        except FaqQuestionUnavailableError:
            return Response(
                {'detail': 'FAQ question not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        except EmptyMessageError as exc:
            return Response(
                {'client_request_id': [str(exc)]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except IdempotencyConflictError as exc:
            return Response(
                {'detail': str(exc)},
                status=status.HTTP_409_CONFLICT,
            )

        replay = getattr(customer_message, 'idempotent_replay', False)
        if not replay:
            # One customer offline notification for the FAQ system reply only.
            schedule_offline_notifications(reply_message)

        http_status = status.HTTP_200_OK if replay else status.HTTP_201_CREATED
        return Response(
            {
                'customer_message': SupportMessageSerializer(customer_message).data,
                'reply_message': SupportMessageSerializer(reply_message).data,
            },
            status=http_status,
        )


class CustomerUnreadSummaryView(APIView):
    """Chat-button badge source. Does not mark messages read."""

    permission_classes = [HasCustomerProfile]

    @extend_schema(
        summary='Customer support unread count',
        description=(
            'Returns the caller conversation public id and customer_unread_count '
            'without marking messages read. Use this for the Chat button badge. '
            'Opening GET /support/inbox/ still clears unread.'
        ),
        responses={200: CustomerUnreadSummarySerializer},
        tags=['Support'],
    )
    def get(self, request):
        conversation, _created = get_or_create_conversation(request.user.customer_profile)
        return Response(
            {
                'conversation_public_id': str(conversation.public_id),
                'customer_unread_count': conversation.customer_unread_count,
            }
        )
