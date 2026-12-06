import time
from django.db import transaction
from django.http import HttpResponse
from .models import AuthWindow


class Headers:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Content-Security-Policy"] = ("default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; "
                                               "frame-ancestors 'none'; base-uri 'none'")
        response["X-Frame-Options"] = "DENY"
        response["Cache-Control"] = "no-store"
        return response


def limit_auth(request, action, limit):
    bucket = f'{action}/{request.META.get("REMOTE_ADDR", "")}'
    minute = int(time.time()) // 60
    with transaction.atomic():
        AuthWindow.objects.filter(minute__lt=minute - 1).delete()
        row, _ = AuthWindow.objects.get_or_create(bucket=bucket, defaults={"minute": minute})
        if row.minute != minute:
            row.minute, row.attempts = minute, 0
        if row.attempts >= limit:
            response = HttpResponse("Слишком много попыток. Повторите через минуту.", status=429)
            response["Retry-After"] = str(60 - int(time.time()) % 60)
            return response
        row.attempts += 1
        row.save(update_fields=["minute", "attempts"])
    return None
