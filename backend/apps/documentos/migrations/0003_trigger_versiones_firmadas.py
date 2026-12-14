"""
RN-06 en la base de datos: una versión firmada es inmutable.

- UPDATE de una versión firmada → error (incluye intentar "desfirmarla").
- DELETE de una versión firmada → error.
- TRUNCATE de la tabla si contiene versiones firmadas → error.
- En versiones NO firmadas tampoco se puede cambiar el contenido (archivo,
  hash, número...): para corregir se sube una versión nueva. Sí se permite
  marcarla como firmada (y registrar su PDF sellado) una sola vez.

Así la regla se cumple aunque alguien escriba SQL directo, y no solo desde la
aplicación. Ver supuestos.md (R-04) sobre el rol de base de datos en producción.
"""

from django.db import migrations

SQL = r"""
CREATE OR REPLACE FUNCTION version_documento_proteger() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.firmada THEN
            RAISE EXCEPTION 'La versión % del documento % está firmada y no se puede eliminar.',
                OLD.numero, OLD.documento_id USING ERRCODE = 'insufficient_privilege';
        END IF;
        RETURN OLD;
    END IF;

    IF OLD.firmada THEN
        RAISE EXCEPTION 'La versión % del documento % está firmada y es inmutable.',
            OLD.numero, OLD.documento_id USING ERRCODE = 'insufficient_privilege';
    END IF;

    IF NEW.documento_id IS DISTINCT FROM OLD.documento_id
       OR NEW.numero IS DISTINCT FROM OLD.numero
       OR NEW.archivo IS DISTINCT FROM OLD.archivo
       OR NEW.nombre_original IS DISTINCT FROM OLD.nombre_original
       OR NEW.extension IS DISTINCT FROM OLD.extension
       OR NEW.tipo_mime IS DISTINCT FROM OLD.tipo_mime
       OR NEW.tamano IS DISTINCT FROM OLD.tamano
       OR NEW.sha256 IS DISTINCT FROM OLD.sha256 THEN
        RAISE EXCEPTION 'El contenido de una versión no se modifica: sube una nueva versión.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER version_documento_inmutable
    BEFORE UPDATE OR DELETE ON documentos_versiondocumento
    FOR EACH ROW EXECUTE FUNCTION version_documento_proteger();

CREATE OR REPLACE FUNCTION version_documento_sin_truncate() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM documentos_versiondocumento WHERE firmada) THEN
        RAISE EXCEPTION 'Hay versiones firmadas: la tabla no se puede vaciar.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER version_documento_sin_truncate
    BEFORE TRUNCATE ON documentos_versiondocumento
    FOR EACH STATEMENT EXECUTE FUNCTION version_documento_sin_truncate();
"""

SQL_REVERSO = """
DROP TRIGGER IF EXISTS version_documento_sin_truncate ON documentos_versiondocumento;
DROP TRIGGER IF EXISTS version_documento_inmutable ON documentos_versiondocumento;
DROP FUNCTION IF EXISTS version_documento_sin_truncate();
DROP FUNCTION IF EXISTS version_documento_proteger();
"""


class Migration(migrations.Migration):
    dependencies = [("documentos", "0002_initial")]

    operations = [migrations.RunSQL(SQL, SQL_REVERSO)]
