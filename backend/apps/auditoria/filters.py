import django_filters

from .models import EventoAuditoria


class EventoAuditoriaFilter(django_filters.FilterSet):
    fecha_desde = django_filters.IsoDateTimeFilter(field_name="fecha", lookup_expr="gte")
    fecha_hasta = django_filters.IsoDateTimeFilter(field_name="fecha", lookup_expr="lte")
    accion = django_filters.CharFilter(lookup_expr="startswith")

    class Meta:
        model = EventoAuditoria
        fields = ["actor", "accion", "objeto_tipo", "objeto_id", "ip"]
