from rest_framework import serializers

from .models import EventoAuditoria


class EventoAuditoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventoAuditoria
        fields = [
            "id", "secuencia", "fecha", "actor", "actor_repr", "accion", "objeto_tipo",
            "objeto_id", "objeto_repr", "datos", "ip", "user_agent", "hash_anterior", "hash",
        ]
        read_only_fields = fields


class ErrorCadenaSerializer(serializers.Serializer):
    secuencia = serializers.IntegerField()
    id = serializers.IntegerField()
    problema = serializers.CharField()


class ResultadoVerificacionSerializer(serializers.Serializer):
    integra = serializers.BooleanField()
    eventos_verificados = serializers.IntegerField()
    primer_error = ErrorCadenaSerializer(allow_null=True)
