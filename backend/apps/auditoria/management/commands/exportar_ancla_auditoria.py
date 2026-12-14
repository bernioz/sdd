import json

from django.core.management.base import BaseCommand

from apps.auditoria.services import ancla_actual


class Command(BaseCommand):
    help = (
        "Imprime el último eslabón de la cadena de auditoría (secuencia y hash) en JSON. "
        "Guárdalo periódicamente FUERA de la base de datos (correo, almacenamiento WORM): "
        "así se detecta incluso una reescritura completa de la cadena."
    )

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(ancla_actual(), ensure_ascii=False))
