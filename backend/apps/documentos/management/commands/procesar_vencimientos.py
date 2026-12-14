from django.core.management.base import BaseCommand

from apps.documentos import vencimientos


class Command(BaseCommand):
    help = "Marca como vencidos los documentos cuya fecha se cumplió y avisa los que están por vencer (HU-35)."

    def handle(self, *args, **options):
        resultado = vencimientos.procesar()
        self.stdout.write(
            f"Vencidos: {resultado['vencidos']} · Avisos por vencer: {resultado['avisados']} · "
            f"Errores: {resultado['errores']}"
        )
