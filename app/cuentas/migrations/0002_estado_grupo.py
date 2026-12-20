import django.db.models.deletion
from django.db import migrations, models

from nucleo.migraciones import dar_permisos_a_administrador


def permisos(apps, schema_editor):
    dar_permisos_a_administrador(apps, ['cuentas', 'tasas'])


class Migration(migrations.Migration):
    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('contenttypes', '0002_remove_content_type_name'),
        ('cuentas', '0001_grupos'),
        ('tasas', '0002_alter_tasacambio_options'),
    ]
    operations = [
        migrations.CreateModel(
            name='EstadoGrupo',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('activo', models.BooleanField(default=True)),
                ('motivo_desactivacion', models.CharField(blank=True, max_length=255)),
                ('grupo', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='estado', to='auth.group')),
            ],
            options={'verbose_name': 'estado de grupo', 'verbose_name_plural': 'estados de grupo',
                     'permissions': [('gestionar_grupos', 'Puede crear grupos y asignar permisos')]},
        ),
        migrations.RunPython(permisos, migrations.RunPython.noop),
    ]
