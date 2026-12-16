from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class Rol(models.TextChoices):
    """
    Perfiles del sistema (decisión del usuario, 14/12/2026; reemplaza HU-01/HU-03/RN-08):
    - Administrador: gestiona todo y ve todos los documentos, pero NO firma.
    - Firmante FEA: firma con FES y FEA; consulta el directorio de usuarios. Es único (RN-09).
    - Firmante FES: firma con FES.
    - Usuario: sube y crea archivos.
    """

    ADMIN = "ADMIN", "Administrador"
    FIRMANTE_FEA = "FIRMANTE_FEA", "Firmante FEA"
    FIRMANTE_FES = "FIRMANTE_FES", "Firmante FES"
    USUARIO = "USUARIO", "Usuario"


ROLES_FIRMANTES = (Rol.FIRMANTE_FEA, Rol.FIRMANTE_FES)


class Area(models.Model):
    """Área de la organización a la que pertenece cada usuario (la administra el admin)."""

    nombre = models.CharField(max_length=100)
    activa = models.BooleanField(default=True)
    # S-162: subáreas de un solo nivel. Quien está en el área principal ve también las
    # carpetas de sus subáreas; quien está en una subárea solo ve las suyas.
    padre = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="subareas",
        help_text="Área principal; vacío si esta es un área principal.",
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "área"
        verbose_name_plural = "áreas"
        ordering = ["nombre"]
        # S-164: el nombre no se repite entre las áreas principales ni entre las subáreas de una
        # misma área; sí puede repetirse bajo áreas distintas («Finanzas › Administración»).
        constraints = [
            models.UniqueConstraint(Lower("nombre"), condition=Q(padre__isnull=True), name="area_nombre_unico"),
            models.UniqueConstraint(Lower("nombre"), "padre", condition=Q(padre__isnull=False),
                                    name="subarea_nombre_unico"),
        ]

    def __str__(self):
        return self.nombre_completo

    @property
    def nombre_completo(self):
        """«Área › Subárea» para las subáreas; el nombre a secas para las principales."""
        return f"{self.padre.nombre} › {self.nombre}" if self.padre_id else self.nombre


class UsuarioManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, email):
        return self.get(email__iexact=email)

    def _crear(self, email, password, **extra):
        if not email:
            raise ValueError("El correo es obligatorio.")
        usuario = self.model(email=self.normalize_email(email).lower(), **extra)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_user(self, email, password=None, **extra):
        extra.setdefault("rol", Rol.USUARIO)
        return self._crear(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        """Usado por `manage.py createsuperuser` para crear el primer administrador."""
        extra["rol"] = Rol.ADMIN
        return self._crear(email, password, **extra)


class Usuario(AbstractBaseUser):
    """
    Usuario del sistema.

    - Cuatro perfiles (`Rol`). Quién firma sale del perfil: Firmante FES y
      Firmante FEA firman con FES; solo el Firmante FEA firma con FEA. El
      administrador no firma.
    - El Firmante FEA es único y lleva historial en `DesignacionFirmanteFEA`;
      el perfil se mantiene sincronizado con la designación vigente
      (ver `services.designar_firmante_fea`).
    - Aprobador sigue como bandera, pero la aprobación está oculta por ahora (S-127).
    - Doble factor por código enviado al correo, obligatorio para todos.
    - Los usuarios nunca se eliminan: se desactivan, para conservar su historial.
    """

    email = models.EmailField("correo", max_length=254, unique=True)
    nombre = models.CharField(max_length=100)
    apellidos = models.CharField(max_length=150, blank=True)
    cargo = models.CharField(max_length=160, blank=True, help_text="Se imprime en el timbre de firma.")
    # S-161: FirmaGob identifica al firmante por su RUN. Formato 12.345.678-9 (validado).
    rut = models.CharField("RUT", max_length=12, blank=True)
    rol = models.CharField(max_length=20, choices=Rol.choices, default=Rol.USUARIO)
    area = models.ForeignKey(Area, null=True, blank=True, on_delete=models.PROTECT, related_name="usuarios")
    es_aprobador = models.BooleanField(default=False)
    is_active = models.BooleanField("activo", default=True)
    debe_cambiar_password = models.BooleanField(
        default=False, help_text="La contraseña fue fijada por un administrador y debe cambiarse."
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    objects = UsuarioManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["nombre"]

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["nombre", "apellidos"]
        constraints = [
            models.UniqueConstraint(Lower("email"), name="usuario_email_unico"),
            models.UniqueConstraint(
                fields=["rol"],
                condition=Q(rol="FIRMANTE_FEA", is_active=True),
                name="un_solo_perfil_firmante_fea",
                violation_error_message="Ya existe un Firmante FEA activo.",
            ),
        ]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    # ---------------------------------------------------------------- roles --
    @property
    def nombre_completo(self):
        return f"{self.nombre} {self.apellidos}".strip()

    @property
    def es_admin(self):
        return self.rol == Rol.ADMIN

    @property
    def es_firmante_autorizado(self):
        """Puede firmar con FES (Firmante FES o Firmante FEA)."""
        return self.is_active and self.rol in ROLES_FIRMANTES

    @property
    def es_firmante_fea(self):
        return self.is_active and self.rol == Rol.FIRMANTE_FEA

    @property
    def puede_aprobar(self):
        """
        Supuesto S-148: aprueba quien firma. El aprobador de un documento con
        firma es su firmante asignado, así que solo los firmantes aprueban.
        """
        return self.is_active and (self.es_aprobador or self.rol in ROLES_FIRMANTES)

    @property
    def puede_ver_directorio(self):
        """Lista de usuarios y sus áreas: administrador y firmantes FES y FEA (S-150)."""
        return self.es_admin or self.es_firmante_autorizado

    @property
    def tiene_2fa(self):
        """El segundo factor es un código enviado al correo: todos lo tienen."""
        return True

    @property
    def requiere_2fa(self):
        return True

    def is_verified(self):
        # django-otp reemplaza este método en request.user cuando hay
        # OTPMiddleware. Fuera de una petición, nunca está verificado.
        return False

    @property
    def permisos(self):
        """Insignias de permisos (HU-02)."""
        lista = []
        if self.puede_aprobar:
            lista.append("aprobador")
        if self.es_firmante_autorizado:
            lista.append("firmante_fes")
        if self.es_firmante_fea:
            lista.append("firmante_fea")
        return lista


class DesignacionFirmanteFEA(models.Model):
    """
    Historial de quién tiene (o tuvo) el permiso Firmante FEA (HU-04).

    Solo puede haber UNA designación vigente: lo garantiza un índice único
    parcial en PostgreSQL (`un_solo_firmante_fea_vigente`).
    El certificado (proveedor, vencimiento) se agrega en la Fase 2.
    """

    usuario = models.ForeignKey(Usuario, on_delete=models.PROTECT, related_name="designaciones_fea")
    vigente = models.BooleanField(default=True)
    desde = models.DateTimeField(auto_now_add=True)
    hasta = models.DateTimeField(null=True, blank=True)
    designado_por = models.ForeignKey(
        Usuario, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    revocado_por = models.ForeignKey(
        Usuario, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    motivo_revocacion = models.CharField(max_length=500, blank=True)

    class Meta:
        verbose_name = "designación de Firmante FEA"
        verbose_name_plural = "designaciones de Firmante FEA"
        ordering = ["-desde"]
        constraints = [
            models.UniqueConstraint(
                fields=["vigente"],
                condition=Q(vigente=True),
                name="un_solo_firmante_fea_vigente",
                violation_error_message="Ya existe un Firmante FEA vigente.",
            ),
            models.CheckConstraint(
                condition=Q(vigente=True, hasta__isnull=True) | Q(vigente=False, hasta__isnull=False),
                name="firmante_fea_vigencia_coherente",
            ),
        ]

    def __str__(self):
        estado = "vigente" if self.vigente else "histórica"
        return f"Firmante FEA {self.usuario} ({estado})"


class Invitacion(models.Model):
    """
    S-165: enlace de un solo uso para que una persona nueva cree su propia contraseña.
    Solo se guarda la huella del token (nunca el token). Reenviar anula la anterior.
    """

    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name="invitaciones")
    huella = models.CharField(max_length=64, unique=True)
    creada_por = models.ForeignKey(Usuario, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    expira = models.DateTimeField()
    fecha_uso = models.DateTimeField(null=True, blank=True)
    fecha_anulacion = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "invitación"
        verbose_name_plural = "invitaciones"
        ordering = ["-fecha_creacion"]

    def vigente(self, ahora=None):
        from django.utils import timezone

        return self.fecha_uso is None and self.fecha_anulacion is None and self.expira > (ahora or timezone.now())
