from rest_framework import serializers

from . import mensajes
from .models import Notificacion


class NotificacionSerializer(serializers.ModelSerializer):
    """
    Aviso dentro del sistema. Si el usuario ya no puede ver el documento (por
    ejemplo, pasó a restringido), el aviso se muestra neutro y sin enlace.
    """

    asunto = serializers.SerializerMethodField()
    documento = serializers.SerializerMethodField()
    datos = serializers.SerializerMethodField()
    detalle = serializers.SerializerMethodField()

    class Meta:
        model = Notificacion
        fields = ["id", "tipo", "asunto", "detalle", "documento", "datos", "leida", "fecha_creacion", "fecha_lectura"]
        read_only_fields = fields

    def _visible(self, obj):
        cache = self.context.setdefault("_visibles", {})
        if obj.documento_id is None:
            return True
        if obj.documento_id not in cache:
            from apps.documentos.acceso import puede_ver

            cache[obj.documento_id] = obj.documento is not None and puede_ver(self.context["request"].user, obj.documento)
        return cache[obj.documento_id]

    def get_asunto(self, obj) -> str:
        return obj.asunto if self._visible(obj) else mensajes.neutro(obj.tipo)

    def get_documento(self, obj) -> int | None:
        return obj.documento_id if self._visible(obj) else None

    def get_datos(self, obj) -> dict:
        return obj.datos if self._visible(obj) else {}

    def get_detalle(self, obj) -> list[str]:
        return mensajes.detalle(obj.tipo, obj.datos) if self._visible(obj) else []


class ResumenNotificacionesSerializer(serializers.Serializer):
    no_leidas = serializers.IntegerField()


class MarcadasSerializer(serializers.Serializer):
    marcadas = serializers.IntegerField()
