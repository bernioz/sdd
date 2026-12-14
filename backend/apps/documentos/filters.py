import django_filters
from django.db.models import Q

from apps.carpetas.models import Carpeta
from apps.flujos.models import TipoFirma

from .constantes import Estado, Visibilidad
from .models import Documento
from .validacion import MIME

FIRMA_FIRMADO = "firmado"
FIRMA_PENDIENTE = "pendiente"
FIRMA_NO_REQUIERE = "no_requiere"


class DocumentoFilter(django_filters.FilterSet):
    """Filtros de HU-09 / HU-10 / CU-08."""

    carpeta = django_filters.NumberFilter(method="filtrar_carpeta")
    incluir_subcarpetas = django_filters.BooleanFilter(method="noop", help_text="Con `carpeta`: incluye subcarpetas.")
    estado = django_filters.MultipleChoiceFilter(choices=Estado.choices)
    tipo = django_filters.MultipleChoiceFilter(
        field_name="version_actual__extension", choices=[(e, e) for e in MIME], help_text="Extensión del archivo."
    )
    visibilidad = django_filters.ChoiceFilter(choices=Visibilidad.choices)
    etiquetas = django_filters.CharFilter(method="filtrar_etiquetas", help_text="Separadas por coma; deben estar todas.")
    firma = django_filters.ChoiceFilter(
        method="filtrar_firma",
        choices=[
            (FIRMA_FIRMADO, "Firmado"),
            (FIRMA_PENDIENTE, "Pendiente de firma"),
            (FIRMA_NO_REQUIERE, "No requiere firma"),
        ],
    )
    tipo_firma = django_filters.ChoiceFilter(field_name="version_actual__tipo_firma", choices=TipoFirma.choices)
    creado_desde = django_filters.DateFilter(field_name="fecha_creacion", lookup_expr="date__gte")
    creado_hasta = django_filters.DateFilter(field_name="fecha_creacion", lookup_expr="date__lte")
    modificado_desde = django_filters.DateFilter(field_name="fecha_actualizacion", lookup_expr="date__gte")
    modificado_hasta = django_filters.DateFilter(field_name="fecha_actualizacion", lookup_expr="date__lte")
    vence_desde = django_filters.DateFilter(field_name="fecha_vencimiento", lookup_expr="gte")
    vence_hasta = django_filters.DateFilter(field_name="fecha_vencimiento", lookup_expr="lte")
    favoritos = django_filters.BooleanFilter(method="filtrar_favoritos")
    por_vencer = django_filters.BooleanFilter(
        method="filtrar_por_vencer",
        help_text="Vigentes o firmados que vencen en los próximos DOCUMENTOS_DIAS_POR_VENCER días (HU-35).",
    )

    class Meta:
        model = Documento
        fields = ["categoria", "autor"]

    def noop(self, qs, name, value):
        return qs

    def filtrar_carpeta(self, qs, name, value):
        if self.form.cleaned_data.get("incluir_subcarpetas"):
            carpeta = Carpeta.objects.filter(pk=value).first()
            if carpeta is None:
                return qs.none()
            return qs.filter(carpeta__ruta__startswith=carpeta.ruta)
        return qs.filter(carpeta_id=value)

    def filtrar_etiquetas(self, qs, name, value):
        etiquetas = [e.strip().lower() for e in value.split(",") if e.strip()]
        return qs.filter(etiquetas__contains=etiquetas) if etiquetas else qs

    def filtrar_firma(self, qs, name, value):
        if value == FIRMA_FIRMADO:
            return qs.filter(version_actual__firmada=True)
        if value == FIRMA_PENDIENTE:
            return qs.filter(estado=Estado.POR_FIRMAR)
        return qs.filter(version_actual__tipo_firma=TipoFirma.SIN_FIRMA)

    def filtrar_por_vencer(self, qs, name, value):
        from .vencimientos import q_por_vencer

        return qs.filter(q_por_vencer()) if value else qs.exclude(q_por_vencer())

    def filtrar_favoritos(self, qs, name, value):
        usuario = self.request.user
        filtro = Q(favoritos__usuario=usuario)
        return qs.filter(filtro) if value else qs.exclude(filtro)
