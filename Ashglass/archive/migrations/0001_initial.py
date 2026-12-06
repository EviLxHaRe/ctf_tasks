from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(name="AuthWindow", fields=[
            ("bucket", models.CharField(max_length=128, primary_key=True, serialize=False)),
            ("minute", models.BigIntegerField(db_index=True)),
            ("attempts", models.PositiveIntegerField(default=0)),
        ])
    ]
