from django.db import models


class AuthWindow(models.Model):
    bucket = models.CharField(max_length=128, primary_key=True)
    minute = models.BigIntegerField(db_index=True)
    attempts = models.PositiveIntegerField(default=0)
