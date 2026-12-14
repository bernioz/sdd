from django.core.management.base import BaseCommand, CommandError

from apps.auditoria.services import verificar_cadena


class Command(BaseCommand):
    help = "Verifica la integridad de la cadena de hashes de la auditoría."

    def handle(self, *args, **options):
        resultado = verificar_cadena()
        if resultado["integra"]:
            self.stdout.write(self.style.SUCCESS(
                f"Cadena íntegra: {resultado['eventos_verificados']} eventos verificados."
            ))
            return
        error = resultado["primer_error"]
        raise CommandError(f"Cadena ALTERADA en el evento #{error['secuencia']}: {error['problema']}")
