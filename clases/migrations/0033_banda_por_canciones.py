"""Fase 122: la banda va por canciones.

Añade `BandaDeGrupo.turnos_previos` y `CambioDeHoy.turno`, y calcula
`turnos_previos` con la regla de antes (la que contaba sesiones), para que lo
ya tocado no se mueva al generar. No toca ningún plan.
"""

from django.db import migrations, models


def calcular_turnos_previos(apps, schema_editor):
    """Los turnos que ya habían empezado contando sesiones: los de antes del primero libre."""
    BandaDeGrupo = apps.get_model("clases", "BandaDeGrupo")
    ClassSession = apps.get_model("clases", "ClassSession")
    for banda in BandaDeGrupo.objects.all():
        sesiones = ClassSession.objects.filter(
            group_id=banda.group_id, closed_at__isnull=False, date__gte=banda.empieza
        )
        if banda.cuenta == "musica":
            sesiones = sesiones.filter(pase_de_lista__aula="musica")
        posicion = max(0, sesiones.count() + banda.ajuste)
        por_turno = max(1, banda.sesiones_por_turno)
        turno, sesion = posicion // por_turno + 1, posicion % por_turno + 1
        libre = turno + 1 if sesion > 1 else turno
        banda.turnos_previos = min(libre - 1, len((banda.plan or {}).get("turnos", [])))
        banda.save(update_fields=["turnos_previos"])


class Migration(migrations.Migration):
    dependencies = [
        ("clases", "0032_reparto_de_cancion"),
    ]

    operations = [
        migrations.AddField(
            model_name="bandadegrupo",
            name="turnos_previos",
            field=models.PositiveSmallIntegerField(
                default=0, verbose_name="Turnos tocados antes de ir por canciones"
            ),
        ),
        migrations.AddField(
            model_name="cambiodehoy",
            name="turno",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AlterUniqueTogether(
            name="cambiodehoy",
            unique_together={("session", "turno", "plaza")},
        ),
        migrations.RunPython(calcular_turnos_previos, migrations.RunPython.noop),
    ]
