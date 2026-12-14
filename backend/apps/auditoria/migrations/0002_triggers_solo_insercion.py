"""
Refuerza en PostgreSQL que la auditoría es de solo inserción: cualquier UPDATE,
DELETE o TRUNCATE sobre la tabla falla, aunque se haga con SQL directo y no
desde la aplicación.

Nota: el dueño de la tabla (o un superusuario) puede deshabilitar triggers.
En producción la aplicación debe conectarse con un rol que NO sea dueño de las
tablas (ver docs/supuestos.md).
"""

from django.db import migrations

SQL = """
CREATE OR REPLACE FUNCTION auditoria_bloquear_cambios() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'La auditoría es de solo inserción: no se permite % sobre %.', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER auditoria_evento_sin_update_delete
    BEFORE UPDATE OR DELETE ON auditoria_eventoauditoria
    FOR EACH ROW EXECUTE FUNCTION auditoria_bloquear_cambios();

CREATE TRIGGER auditoria_evento_sin_truncate
    BEFORE TRUNCATE ON auditoria_eventoauditoria
    FOR EACH STATEMENT EXECUTE FUNCTION auditoria_bloquear_cambios();
"""

SQL_REVERSO = """
DROP TRIGGER IF EXISTS auditoria_evento_sin_truncate ON auditoria_eventoauditoria;
DROP TRIGGER IF EXISTS auditoria_evento_sin_update_delete ON auditoria_eventoauditoria;
DROP FUNCTION IF EXISTS auditoria_bloquear_cambios();
"""


class Migration(migrations.Migration):
    dependencies = [("auditoria", "0001_initial")]

    operations = [migrations.RunSQL(SQL, SQL_REVERSO)]
