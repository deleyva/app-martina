from django.db import migrations, models
from django.utils import timezone


def ocultar_las_terminadas(apps, schema_editor):
    """Una sola vez: las encuestas que ya han terminado quedan ocultas (fase 121).

    Las que terminen después no se ocultan solas: eso lo decide quien las administra.
    """
    Survey = apps.get_model("songs_ranking", "Survey")
    Survey.objects.filter(voting_phase_end__lt=timezone.now()).update(hidden=True)


class Migration(migrations.Migration):
    dependencies = [
        ("songs_ranking", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="survey",
            name="hidden",
            field=models.BooleanField(default=False, verbose_name="Hidden"),
        ),
        migrations.RunPython(ocultar_las_terminadas, migrations.RunPython.noop),
    ]
