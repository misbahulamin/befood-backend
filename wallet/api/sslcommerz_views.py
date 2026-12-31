"""SSLCOMMERZ hosted checkout: customer API, IPN and browser callbacks."""

from django.shortcuts import get_object_or_404, render
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from wallet.api.permissions import IsVerifiedWalletCustomer
from wallet.api.sslcommerz_serializers import (
    SslcommerzConfigSerializer,
    SslcommerzSessionRequestSerializer,
    SslcommerzSessionSerializer,
)
from wallet.models import GatewayRechargeSession
from wallet.services import sslcommerz_client as client
from wallet.services import sslcommerz_recharge as service
from wallet.services.ledger import WalletError

Status = GatewayRechargeSession.Status


class SslcommerzConfigView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Is SSLCOMMERZ online recharge available',
        responses={200: SslcommerzConfigSerializer},
    )
    def get(self, request):
        return Response({'enabled': client.is_enabled(), 'is_sandbox': True})


class SslcommerzSessionCreateView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Start an online recharge',
        description=(
            'Creates an SSLCOMMERZ session and returns gateway_url for a browser. The wallet is '
            'credited only after the gateway confirms the payment to the backend. Repeating a '
            'request with the same Idempotency-Key returns the same session.'
        ),
        request=SslcommerzSessionRequestSerializer,
        parameters=[
            OpenApiParameter(
                name='Idempotency-Key',
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
            ),
        ],
        responses={
            200: SslcommerzSessionSerializer,
            400: OpenApiResponse(description='Invalid amount, below minimum or frozen wallet'),
            403: OpenApiResponse(description='Not verified, or ONLINE_RECHARGE_DISABLED'),
            409: OpenApiResponse(description='Idempotency conflict'),
            502: OpenApiResponse(description='GATEWAY_UNAVAILABLE'),
        },
    )
    def post(self, request):
        from wallet.api.views import _funding_error_response

        serializer = SslcommerzSessionRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = request.headers.get('Idempotency-Key') or None
        if key and len(key) > 64:
            return Response(
                {'detail': 'Idempotency-Key must have at most 64 characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            session = service.start_recharge(
                request.user.customer_profile,
                serializer.validated_data['amount'],
                idempotency_key=key,
            )
        except service.OnlineRechargeDisabledError as exc:
            return Response(
                {'detail': str(exc), 'code': exc.code}, status=status.HTTP_403_FORBIDDEN
            )
        except service.GatewayUnavailableError as exc:
            return Response(
                {'detail': str(exc), 'code': exc.code}, status=status.HTTP_502_BAD_GATEWAY
            )
        except WalletError as exc:
            return _funding_error_response(exc)
        return Response(SslcommerzSessionSerializer(session).data)


class SslcommerzSessionDetailView(APIView):
    permission_classes = [IsVerifiedWalletCustomer]

    @extend_schema(
        tags=['Customer Wallet'],
        summary='Get the state of an online recharge',
        description='Also checks an unfinished session with the gateway, at most every 5 seconds.',
        responses={
            200: SslcommerzSessionSerializer,
            404: OpenApiResponse(description='No such session for this customer'),
        },
    )
    def get(self, request, public_id):
        session = get_object_or_404(
            GatewayRechargeSession.objects.select_related('wallet', 'wallet_transaction'),
            public_id=public_id,
            wallet__customer=request.user.customer_profile,
        )
        return Response(SslcommerzSessionSerializer(service.refresh_session(session)).data)


class SslcommerzIpnView(APIView):
    """Server-to-server notice. Its content is only a hint: the Validation API decides."""

    authentication_classes = []
    permission_classes = []

    @extend_schema(exclude=True)
    def post(self, request):
        if not client.is_enabled():
            return Response(status=status.HTTP_404_NOT_FOUND)
        if not client.has_valid_signature(request.data):
            return Response({'detail': 'Invalid signature.'}, status=status.HTTP_400_BAD_REQUEST)
        session = service.find_by_tran_id(request.data.get('tran_id'))
        if session is None:
            return Response(status=status.HTTP_404_NOT_FOUND)

        state = str(request.data.get('status')).upper()
        if state in {'VALID', 'VALIDATED'}:
            try:
                service.confirm_payment(session, str(request.data.get('val_id') or ''))
            except client.SslcommerzError:
                # Not acknowledged; the status check settles it if no second notice comes.
                return Response(status=status.HTTP_503_SERVICE_UNAVAILABLE)
        elif state == 'CANCELLED':
            service.mark_unpaid(session, Status.CANCELLED)
        elif state in {'FAILED', 'EXPIRED', 'UNATTEMPTED'}:
            service.mark_unpaid(
                session,
                Status.FAILED if state == 'FAILED' else Status.EXPIRED,
                'payment_failed' if state == 'FAILED' else 'session_expired',
            )
        return Response({'detail': 'OK'})


class SslcommerzCallbackView(APIView):
    """
    Page the customer's browser lands on after the payment page.

    A browser can send anything, so success is never taken from the request: it is
    confirmed with the Validation API. The secret tran_id is needed to reach a session.
    """

    authentication_classes = []
    permission_classes = []

    @extend_schema(exclude=True)
    def post(self, request, outcome):
        session = service.find_by_tran_id(request.data.get('tran_id'))
        if session is not None and client.is_enabled():
            if outcome == 'success':
                try:
                    session = service.confirm_payment(
                        session, str(request.data.get('val_id') or '')
                    )
                except client.SslcommerzError:
                    pass
            elif outcome == 'cancel':
                service.mark_unpaid(session, Status.CANCELLED)
            else:
                service.mark_unpaid(session, Status.FAILED, 'payment_failed')
        return self._page(request, session)

    @extend_schema(exclude=True)
    def get(self, request, outcome):
        # A reload or a typed address: show a neutral page and change nothing.
        return self._page(request, None)

    @staticmethod
    def _page(request, session):
        state = session.status if session is not None else 'unknown'
        if state not in {Status.COMPLETED, Status.FAILED, Status.CANCELLED}:
            state = 'processing'
        response = render(
            request._request, 'wallet/sslcommerz_result.html', {'state': state, 'session': session}
        )
        response['Cache-Control'] = 'no-store'
        response['Referrer-Policy'] = 'no-referrer'
        return response
