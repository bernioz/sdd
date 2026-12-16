from django.urls import path

from . import views_auth as v

urlpatterns = [
    path("sesion/", v.SesionView.as_view(), name="auth-sesion"),
    path("login/", v.LoginView.as_view(), name="auth-login"),
    path("logout/", v.LogoutView.as_view(), name="auth-logout"),
    path("2fa/verificar/", v.Verificar2FAView.as_view(), name="auth-2fa-verificar"),
    path("2fa/reenviar/", v.Reenviar2FAView.as_view(), name="auth-2fa-reenviar"),
    path("cambiar-password/", v.CambiarPasswordView.as_view(), name="auth-cambiar-password"),
    path("recuperar/solicitar/", v.RecuperarSolicitarView.as_view(), name="auth-recuperar-solicitar"),
    path("recuperar/reenviar/", v.RecuperarReenviarView.as_view(), name="auth-recuperar-reenviar"),
    path("recuperar/confirmar/", v.RecuperarConfirmarView.as_view(), name="auth-recuperar-confirmar"),
    path("invitacion/consultar/", v.InvitacionConsultarView.as_view(), name="auth-invitacion-consultar"),
    path("invitacion/aceptar/", v.InvitacionAceptarView.as_view(), name="auth-invitacion-aceptar"),
]
