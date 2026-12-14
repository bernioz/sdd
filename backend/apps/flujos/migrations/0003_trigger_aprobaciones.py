"""Las decisiones de aprobación son evidencia: solo inserción, también en la BD."""

from django.db import migrations

SQL = """
CREATE OR REPLACE FUNCTION aprobacion_bloquear_cambios() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Las decisiones de aprobación son de solo inserción: no se permite %.', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER aprobacion_sin_update_delete
    BEFORE UPDATE OR DELETE ON flujos_aprobacion
    FOR EACH ROW EXECUTE FUNCTION aprobacion_bloquear_cambios();

CREATE TRIGGER aprobacion_sin_truncate
    BEFORE TRUNCATE ON flujos_aprobacion
    FOR EACH STATEMENT EXECUTE FUNCTION aprobacion_bloquear_cambios();
"""

SQL_REVERSO = """
DROP TRIGGER IF EXISTS aprobacion_sin_truncate ON flujos_aprobacion;
DROP TRIGGER IF EXISTS aprobacion_sin_update_delete ON flujos_aprobacion;
DROP FUNCTION IF EXISTS aprobacion_bloquear_cambios();
"""


class Migration(migrations.Migration):
    dependencies = [("flujos", "0002_aprobacion_solicitudcambioflujo")]

    operations = [migrations.RunSQL(SQL, SQL_REVERSO)]
