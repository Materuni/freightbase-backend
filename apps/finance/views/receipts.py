from django.core.exceptions import ValidationError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsFinance, IsTenantMember
from apps.directory.models import Client
from apps.finance.models import ClientReceipt
from apps.finance.services import receipts

_OBJECT = {"application/json": {"type": "object"}}


class ClientReceiptViewSet(TenantScopedMixin, viewsets.GenericViewSet):
    """Money received from clients. Reading is any tenant member; recording,
    applying credit and cancelling are Finance — the same gate as recording a
    payment on a single invoice."""

    permission_classes = [IsAuthenticated, IsTenantMember]
    queryset = ClientReceipt.internal.none()

    def get_queryset(self):
        return receipts.receipt_queryset(self.request.query_params)

    def get_permissions(self):
        if self.action in ("create", "cancel", "apply_credit"):
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    def _client(self, raw):
        try:
            return Client.internal.filter(pk=raw).first() if raw else None
        except (ValueError, TypeError, ValidationError):
            return None

    @extend_schema(
        summary="List client receipts",
        parameters=[
            OpenApiParameter("source", str, description="clearance | transport"),
            OpenApiParameter("client", str), OpenApiParameter("currency", str),
            OpenApiParameter("status", str, description="active (default) | cancelled | all"),
            OpenApiParameter("credit", bool, description="Only receipts with credit left."),
            OpenApiParameter("from", str), OpenApiParameter("to", str), OpenApiParameter("search", str),
        ],
        responses={200: dict},
    )
    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        response = self.get_paginated_response([receipts.serialize_receipt(r) for r in page])
        # The tab's header line: which clients have money not yet on an invoice.
        response.data["credit"] = receipts.credit_summary(request.query_params)
        return response

    @extend_schema(summary="Get one client receipt", responses={200: dict})
    def retrieve(self, request, pk=None):
        receipt = self._receipt(pk)
        if receipt is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(receipts.serialize_receipt(receipt))

    def _receipt(self, pk):
        try:
            return ClientReceipt.internal.select_related("client", "recorded_by").filter(pk=pk).first()
        except (ValueError, TypeError, ValidationError):
            return None

    @extend_schema(
        summary="Record money received from a client and split it across invoices",
        description=("Body: client, currency, amount, receipt_date, payment_method (cash|bank|mobile|cheque), "
                     "reference, notes, allocations [{invoice, amount}]. Send an Idempotency-Key header: the "
                     "same key sent twice records once (200 instead of 201)."),
        request=_OBJECT, responses={201: dict, 200: dict},
    )
    def create(self, request):
        key = request.headers.get("Idempotency-Key") or request.data.get("idempotency_key")
        try:
            receipt, replayed = receipts.record_receipt(request.user, request.data, idempotency_key=key)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(receipts.serialize_receipt(receipt),
                        status=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED)

    @extend_schema(summary="Cancel a receipt and its splits", request=_OBJECT, responses={200: dict})
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        receipt = self._receipt(pk)
        if receipt is None:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            receipt = receipts.cancel_receipt(request.user, receipt, request.data.get("reason"))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(receipts.serialize_receipt(receipt))

    @extend_schema(
        summary="Apply a client's unused credit to invoices",
        description="Body: client, currency, allocations [{invoice, amount}]. Oldest receipt is used first.",
        request=_OBJECT, responses={200: dict},
    )
    @action(detail=False, methods=["post"], url_path="apply-credit")
    def apply_credit(self, request):
        client = self._client(request.data.get("client"))
        if client is None:
            return Response({"detail": "Choose the client."}, status=status.HTTP_400_BAD_REQUEST)
        currency = str(request.data.get("currency") or "").upper()
        try:
            left = receipts.apply_credit(request.user, client, currency, request.data.get("allocations"))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"client": str(client.id), "currency": currency, "credit": str(left)})

    @extend_schema(
        summary="A client's open invoices and unused credit in one currency",
        parameters=[OpenApiParameter("client", str, required=True), OpenApiParameter("currency", str, required=True),
                    OpenApiParameter("source", str, description="clearance | transport")],
        responses={200: dict},
    )
    @action(detail=False, methods=["get"], url_path="open-invoices")
    def open_invoices(self, request):
        client = self._client(request.query_params.get("client"))
        currency = str(request.query_params.get("currency") or "").upper()
        if client is None or not currency:
            return Response({"detail": "client and currency are required."}, status=status.HTTP_400_BAD_REQUEST)
        invoices = receipts.open_invoices(client, currency, request.query_params.get("source"))
        return Response({
            "client": str(client.id),
            "currency": currency,
            "credit": str(receipts.credit(client, currency)),
            "invoices": [receipts.serialize_open_invoice(i) for i in invoices],
        })
