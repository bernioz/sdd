"""
Servicios de usuarios y permisos. Toda modificación de usuarios pasa por aquí,
dentro de una transacción y con su evento de auditoría (RN-04).
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auditoria import acciones
from apps.auditoria.services import registrar_evento
from apps.core.errores import Conflicto, ErrorNegocio, SinPermiso

from .models import Area, DesignacionFirmanteFEA, Rol, Usuario

CAMPOS_EDITABLES = ("email", "nombre", "apellidos", "cargo", "rut", "rol", "area", "es_aprobador")


def normalizar_rut(valor):
    """S-161: «12345678-5» / «12.345.678-5» → «12.345.678-5»; vacío → «». Valida el dígito verificador."""
    import re

    limpio = re.sub(r"[^0-9kK]", "", valor or "").upper()
    if not limpio:
        return ""
    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit() or not 6 <= len(cuerpo) <= 8:
        raise ErrorNegocio("El RUT no es válido.", codigo="rut_invalido", detalles={"rut": ["El RUT no es válido."]})
    suma, factor = 0, 2
    for d in reversed(cuerpo):
        suma += int(d) * factor
        factor = 2 if factor == 7 else factor + 1
    esperado = {11: "0", 10: "K"}.get(11 - suma % 11, str(11 - suma % 11))
    if dv != esperado:
        raise ErrorNegocio("El dígito verificador del RUT no es correcto.", codigo="rut_invalido",
                           detalles={"rut": ["El dígito verificador del RUT no es correcto."]})
    return f"{int(cuerpo):,}".replace(",", ".") + f"-{dv}"


def _validar_rut_libre(rut, excluir_pk=None):
    if rut and Usuario.objects.filter(rut=rut).exclude(pk=excluir_pk).exists():
        raise Conflicto("Ya existe un usuario con ese RUT.", codigo="rut_duplicado")


def _foto(usuario):
    datos = {campo: getattr(usuario, campo) for campo in CAMPOS_EDITABLES if campo != "area"}
    datos["area"] = usuario.area_id
    datos["activo"] = usuario.is_active
    return datos


def _exigir_admin(ctx):
    if not (ctx.actor and ctx.actor.es_admin):
        raise SinPermiso("Esta acción es exclusiva de administradores.", codigo="requiere_administrador")


def _validar_area(area):
    if area is not None and not Area.objects.filter(pk=area.pk, activa=True).exists():
        raise ErrorNegocio("El área elegida está desactivada.", codigo="area_inactiva")


def _validar_email_libre(email, excluir_pk=None):
    qs = Usuario.objects.filter(email__iexact=email)
    if excluir_pk:
        qs = qs.exclude(pk=excluir_pk)
    if qs.exists():
        raise Conflicto("Ya existe un usuario con ese correo.", codigo="email_duplicado")


def _hay_otro_admin_activo(usuario):
    return Usuario.objects.filter(rol=Rol.ADMIN, is_active=True).exclude(pk=usuario.pk).exists()


@transaction.atomic
def crear_usuario(ctx, *, email, nombre, password_temporal=None, apellidos="", cargo="", rol=Rol.USUARIO,
                  area=None, es_aprobador=False, confirmar_reasignacion=False, rut=""):
    """
    Crea un usuario. Sin `password_temporal` (lo normal, S-165) queda sin contraseña y se
    le envía una invitación al correo para que la cree; `usuario.invitacion_enviada` dice
    si el correo salió. Con `password_temporal` (datos de prueba) debe cambiarla al entrar.
    Si el perfil es Firmante FEA, se le designa como tal (exige confirmar si ya hay otro;
    el anterior pasa a Firmante FES).
    """
    _exigir_admin(ctx)
    email = email.strip().lower()
    _validar_email_libre(email)
    _validar_area(area)
    rut = normalizar_rut(rut)
    _validar_rut_libre(rut)
    usuario = Usuario(
        email=email,
        nombre=nombre,
        apellidos=apellidos,
        cargo=(cargo or "").strip(),
        rut=rut,
        # El perfil FEA lo asigna la designación, para mantenerlos sincronizados.
        rol=Rol.FIRMANTE_FES if rol == Rol.FIRMANTE_FEA else rol,
        area=area,
        es_aprobador=es_aprobador,
        debe_cambiar_password=bool(password_temporal),
    )
    if password_temporal:
        usuario.set_password(password_temporal)
    else:
        usuario.set_unusable_password()
    usuario.save()
    registrar_evento(ctx, acciones.USUARIO_CREADO, usuario, {"despues": _foto(usuario)})
    if rol == Rol.FIRMANTE_FEA:
        designar_firmante_fea(ctx, usuario, confirmar_reasignacion=confirmar_reasignacion)
        usuario.refresh_from_db()
    usuario.invitacion_enviada = None
    if not password_temporal:
        from . import invitaciones

        # Último paso de la creación: si el correo falla, la cuenta y la invitación quedan y se reenvía.
        usuario.invitacion_enviada = invitaciones.invitar(ctx, usuario)
    return usuario


@transaction.atomic
def actualizar_usuario(ctx, usuario, *, confirmar_reasignacion=False, **cambios):
    _exigir_admin(ctx)
    desconocidos = set(cambios) - set(CAMPOS_EDITABLES)
    if desconocidos:
        raise ErrorNegocio(f"Campos no editables: {', '.join(sorted(desconocidos))}.", codigo="campos_no_editables")

    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    antes = _foto(usuario)
    rol_nuevo = cambios.pop("rol", usuario.rol)

    if "email" in cambios:
        cambios["email"] = cambios["email"].strip().lower()
        _validar_email_libre(cambios["email"], excluir_pk=usuario.pk)
    if "area" in cambios:
        _validar_area(cambios["area"])
    if "rut" in cambios:
        cambios["rut"] = normalizar_rut(cambios["rut"])
        _validar_rut_libre(cambios["rut"], excluir_pk=usuario.pk)

    for campo, valor in cambios.items():
        setattr(usuario, campo, valor)

    if antes["rol"] == Rol.ADMIN and rol_nuevo != Rol.ADMIN and usuario.is_active and not _hay_otro_admin_activo(usuario):
        raise ErrorNegocio("No se puede quitar el perfil al último administrador activo.", codigo="ultimo_administrador")

    # El perfil Firmante FEA va de la mano con la designación (única, con historial).
    if rol_nuevo != Rol.FIRMANTE_FEA:
        usuario.rol = rol_nuevo
    usuario.save()
    if antes["rol"] == Rol.FIRMANTE_FEA and rol_nuevo != Rol.FIRMANTE_FEA:
        actual = DesignacionFirmanteFEA.objects.select_for_update().filter(vigente=True, usuario=usuario).first()
        if actual:
            _cerrar_designacion(ctx, actual, "Cambio de perfil.")
    if rol_nuevo == Rol.FIRMANTE_FEA and antes["rol"] != Rol.FIRMANTE_FEA:
        designar_firmante_fea(ctx, usuario, confirmar_reasignacion=confirmar_reasignacion)
    usuario.refresh_from_db()

    despues = _foto(usuario)
    diferencias = {k: {"antes": antes[k], "despues": despues[k]} for k in despues if antes[k] != despues[k]}
    if diferencias:
        registrar_evento(ctx, acciones.USUARIO_ACTUALIZADO, usuario, {"cambios": diferencias})
    return usuario


@transaction.atomic
def pendientes_del_usuario(usuario, limite=20):
    """
    V-06 / S-163: documentos que esperan la revisión o la firma de `usuario` (firmante
    asignado, aprobador o firmante previo). Se muestran antes de desactivarlo: si se
    desactiva, quedan detenidos hasta que su autor pida un cambio de flujo (S-155).
    """
    from django.db.models import Q

    from apps.documentos.constantes import Estado
    from apps.documentos.models import Documento
    from apps.firmas.previos import q_previo_pendiente

    q_firma = Q(estado=Estado.POR_FIRMAR, version_actual__firmante=usuario)
    q_revision = Q(estado=Estado.EN_REVISION, version_actual__aprobador=usuario)
    q_previo = q_previo_pendiente(usuario) & Q(estado__in=[Estado.EN_REVISION, Estado.POR_FIRMAR])
    qs = Documento.objects.filter(en_papelera=False).filter(q_firma | q_revision | q_previo).distinct()
    total = qs.count()
    documentos = []
    for doc in qs.select_related("version_actual").order_by("fecha_estado")[:limite]:
        if doc.estado == Estado.POR_FIRMAR and doc.version_actual.firmante_id == usuario.pk:
            espera = "Su firma"
        elif doc.estado == Estado.EN_REVISION and doc.version_actual.aprobador_id == usuario.pk:
            espera = "Su revisión"
        else:
            espera = "Su firma previa"
        documentos.append({"id": doc.pk, "titulo": doc.titulo, "estado": doc.estado,
                           "estado_etiqueta": doc.get_estado_display(), "espera": espera})
    return {"total": total, "documentos": documentos}


def desactivar_usuario(ctx, usuario, motivo=""):
    """
    Un usuario desactivado no puede iniciar sesión y pierde de inmediato las
    sesiones abiertas (Django descarta la sesión de usuarios inactivos), pero su
    historial se conserva (HU-01).
    """
    _exigir_admin(ctx)
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    if usuario.pk == ctx.actor.pk:
        raise ErrorNegocio("No puedes desactivar tu propia cuenta.", codigo="autodesactivacion")
    if not usuario.is_active:
        return usuario
    if usuario.es_admin and not _hay_otro_admin_activo(usuario):
        raise ErrorNegocio("No se puede desactivar al último administrador activo.", codigo="ultimo_administrador")
    usuario.is_active = False
    usuario.save(update_fields=["is_active", "fecha_actualizacion"])
    registrar_evento(ctx, acciones.USUARIO_DESACTIVADO, usuario, {"motivo": motivo})
    return usuario


@transaction.atomic
def activar_usuario(ctx, usuario, motivo=""):
    _exigir_admin(ctx)
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    if usuario.is_active:
        return usuario
    usuario.is_active = True
    campos = ["is_active", "fecha_actualizacion"]
    if (
        usuario.rol == Rol.FIRMANTE_FEA
        and not DesignacionFirmanteFEA.objects.filter(vigente=True, usuario=usuario).exists()
    ):
        # Mientras estuvo desactivado se designó a otra persona: vuelve como Firmante FES.
        usuario.rol = Rol.FIRMANTE_FES
        campos.append("rol")
    usuario.save(update_fields=campos)
    registrar_evento(ctx, acciones.USUARIO_ACTIVADO, usuario, {"motivo": motivo})
    return usuario


@transaction.atomic
def restablecer_password(ctx, usuario, password_temporal):
    """Fija una contraseña temporal. Cierra las sesiones abiertas del usuario."""
    _exigir_admin(ctx)
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    usuario.set_password(password_temporal)
    usuario.debe_cambiar_password = True
    usuario.save()
    registrar_evento(ctx, acciones.PASSWORD_RESTABLECIDA, usuario)
    return usuario


@transaction.atomic
def cambiar_password_propia(ctx, usuario, actual, nueva):
    if not usuario.check_password(actual):
        raise ErrorNegocio("La contraseña actual no es correcta.", codigo="password_actual_incorrecta")
    if actual == nueva:
        raise ErrorNegocio("La nueva contraseña debe ser distinta de la actual.", codigo="password_repetida")
    usuario.set_password(nueva)
    usuario.debe_cambiar_password = False
    usuario.save()
    registrar_evento(ctx, acciones.PASSWORD_CAMBIADA, usuario)
    return usuario


# --------------------------------------------------------------------------- #
# Firmante FEA (único en el sistema)
# --------------------------------------------------------------------------- #
def firmante_fea_vigente():
    return DesignacionFirmanteFEA.objects.select_related("usuario").filter(vigente=True).first()


@transaction.atomic
def designar_firmante_fea(ctx, usuario, *, confirmar_reasignacion=False, motivo=""):
    """
    Designa al Firmante FEA. Si ya hay otra persona, exige confirmar la
    reasignación (HU-04, CU-09 A2) y la persona anterior pierde el permiso.
    """
    _exigir_admin(ctx)
    if not usuario.is_active:
        raise ErrorNegocio("No se puede designar a un usuario desactivado.", codigo="usuario_inactivo")
    if usuario.es_admin:
        raise ErrorNegocio(
            "Un administrador no puede ser Firmante FEA: los administradores no firman.",
            codigo="admin_no_firma",
        )

    actual = DesignacionFirmanteFEA.objects.select_for_update().select_related("usuario").filter(vigente=True).first()
    if actual and actual.usuario_id == usuario.pk:
        Usuario.objects.filter(pk=usuario.pk).update(rol=Rol.FIRMANTE_FEA)
        usuario.rol = Rol.FIRMANTE_FEA
        return actual
    if actual and not confirmar_reasignacion:
        raise Conflicto(
            f"El permiso Firmante FEA lo tiene actualmente {actual.usuario.nombre_completo} "
            f"({actual.usuario.email}). Confirma la reasignación para continuar.",
            codigo="requiere_confirmar_reasignacion",
            detalles={
                "firmante_actual": {
                    "id": actual.usuario_id,
                    "nombre": actual.usuario.nombre_completo,
                    "email": actual.usuario.email,
                }
            },
        )
    if actual:
        _cerrar_designacion(ctx, actual, motivo or "Reasignación a otra persona.")

    try:
        with transaction.atomic():
            Usuario.objects.filter(pk=usuario.pk).update(rol=Rol.FIRMANTE_FEA)
            usuario.rol = Rol.FIRMANTE_FEA
            nueva = DesignacionFirmanteFEA.objects.create(usuario=usuario, designado_por=ctx.actor)
    except IntegrityError as exc:  # otra designación concurrente ganó la carrera
        raise Conflicto(
            "Otro administrador modificó el Firmante FEA al mismo tiempo. Inténtalo de nuevo.",
            codigo="firmante_fea_concurrente",
        ) from exc

    registrar_evento(
        ctx,
        acciones.FIRMANTE_FEA_DESIGNADO,
        usuario,
        {"designacion_id": nueva.pk, "anterior_usuario_id": actual.usuario_id if actual else None, "motivo": motivo},
    )
    return nueva


def _cerrar_designacion(ctx, designacion, motivo):
    """Cierra la designación; la persona sigue firmando con FES (pasa a Firmante FES)."""
    Usuario.objects.filter(pk=designacion.usuario_id, rol=Rol.FIRMANTE_FEA).update(rol=Rol.FIRMANTE_FES)
    if designacion.usuario.rol == Rol.FIRMANTE_FEA:
        designacion.usuario.rol = Rol.FIRMANTE_FES
    designacion.vigente = False
    designacion.hasta = timezone.now()
    designacion.revocado_por = ctx.actor
    designacion.motivo_revocacion = motivo[:500]
    designacion.save()
    registrar_evento(
        ctx,
        acciones.FIRMANTE_FEA_REVOCADO,
        designacion.usuario,
        {"designacion_id": designacion.pk, "motivo": motivo},
    )


@transaction.atomic
def revocar_firmante_fea(ctx, motivo=""):
    _exigir_admin(ctx)
    actual = DesignacionFirmanteFEA.objects.select_for_update().select_related("usuario").filter(vigente=True).first()
    if not actual:
        raise ErrorNegocio("No hay un Firmante FEA designado.", codigo="sin_firmante_fea", status_code=404)
    _cerrar_designacion(ctx, actual, motivo or "Revocación.")
    return actual


# --------------------------------------------------------------------------- #
# Áreas
# --------------------------------------------------------------------------- #
def _validar_nombre_area(nombre, excluir_pk=None, padre=None):
    """S-164: único entre las áreas principales, o entre las subáreas de la misma área."""
    nombre = (nombre or "").strip()
    if not nombre:
        raise ErrorNegocio("El nombre del área es obligatorio.", codigo="validacion")
    qs = Area.objects.filter(nombre__iexact=nombre, padre=padre)
    if excluir_pk:
        qs = qs.exclude(pk=excluir_pk)
    if qs.exists():
        donde = f"en «{padre.nombre}»" if padre else "entre las áreas principales"
        raise Conflicto(f"Ya existe un área con ese nombre {donde}.", codigo="area_duplicada")
    return nombre


def _validar_padre(padre, area=None):
    """S-162: la subárea cuelga de un área principal activa; un solo nivel."""
    if padre is None:
        return None
    padre = Area.objects.get(pk=padre.pk)  # estado actual, no el de la instancia recibida
    if area is not None and padre.pk == area.pk:
        raise ErrorNegocio("Un área no puede estar dentro de sí misma.", codigo="area_circular")
    if padre.padre_id is not None:
        raise ErrorNegocio(
            f"«{padre.nombre}» ya es una subárea: solo se permite un nivel de subáreas.", codigo="subarea_anidada"
        )
    if not padre.activa:
        raise ErrorNegocio(f"El área «{padre.nombre}» está desactivada.", codigo="area_inactiva")
    if area is not None and area.subareas.exists():
        raise ErrorNegocio(
            "Esta área tiene subáreas: no puede pasar a ser subárea de otra.", codigo="area_con_subareas"
        )
    return padre


def _foto_area(area):
    return {"nombre": area.nombre, "activa": area.activa, "padre": area.padre_id}


@transaction.atomic
def crear_area(ctx, *, nombre, padre=None):
    _exigir_admin(ctx)
    padre = _validar_padre(padre)
    area = Area.objects.create(nombre=_validar_nombre_area(nombre, padre=padre), padre=padre)
    registrar_evento(ctx, acciones.AREA_CREADA, area, _foto_area(area))
    return area


@transaction.atomic
def actualizar_area(ctx, area, **cambios):
    _exigir_admin(ctx)
    area = Area.objects.select_for_update().get(pk=area.pk)
    antes = _foto_area(area)
    if "padre" in cambios and (cambios["padre"].pk if cambios["padre"] else None) != area.padre_id:
        area.padre = _validar_padre(cambios["padre"], area)
    if "nombre" in cambios or "padre" in cambios:  # al mover el área, su nombre no debe chocar en el destino
        area.nombre = _validar_nombre_area(cambios.get("nombre", area.nombre), excluir_pk=area.pk, padre=area.padre)
    if "activa" in cambios:
        area.activa = cambios["activa"]
    area.save()
    despues = _foto_area(area)
    if antes != despues:
        registrar_evento(ctx, acciones.AREA_ACTUALIZADA, area, {"antes": antes, "despues": despues})
    return area
