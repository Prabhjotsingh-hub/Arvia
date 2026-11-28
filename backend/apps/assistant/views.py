from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.assistant.models import Conversation
from apps.assistant.serializers import (
    ConversationDetailSerializer, ConversationSerializer, MessageSerializer, SendMessageSerializer,
)
from apps.assistant.services import AssistantService
from apps.core.permissions import IsOrgMember


class ConversationViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsOrgMember]

    def get_queryset(self):
        queryset = Conversation.objects.filter(user=self.request.user)
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("messages")
        return queryset

    def get_serializer_class(self):
        return ConversationDetailSerializer if self.action == "retrieve" else ConversationSerializer

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, organization=self.request.user.organization)

    @action(detail=True, methods=["post"], throttle_classes=[ScopedRateThrottle], throttle_scope="assistant")
    def messages(self, request, pk=None):
        conversation = self.get_object()
        serializer = SendMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = AssistantService().reply(conversation, serializer.validated_data["content"])
        return Response(MessageSerializer(message).data, status=status.HTTP_201_CREATED)
