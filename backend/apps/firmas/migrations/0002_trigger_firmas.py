"""La evidencia de firma es de solo inserción, también en la base de datos (HU-27)."""

from django.db import migrations

SQL = """
CREATE OR REPLACE FUNCTION firma_bloquear_cambios() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'La evidencia de firma es de solo inserción: no se permite %.', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER firma_sin_update_delete
    BEFORE UPDATE OR DELETE ON firmas_firma
    FOR EACH ROW EXECUTE FUNCTION firma_bloquear_cambios();

CREATE TRIGGER firma_sin_truncate
    BEFORE TRUNCATE ON firmas_firma
    FOR EACH STATEMENT EXECUTE FUNCTION firma_bloquear_cambios();
"""

SQL_REVERSO = """
DROP TRIGGER IF EXISTS firma_sin_truncate ON firmas_firma;
DROP TRIGGER IF EXISTS firma_sin_update_delete ON firmas_firma;
DROP FUNCTION IF EXISTS firma_bloquear_cambios();
"""


class Migration(migrations.Migration):
    dependencies = [("firmas", "0001_solicitudes_y_firmas")]

    operations = [migrations.RunSQL(SQL, SQL_REVERSO)]
