import base64
import binascii
import os
import re
from fnmatch import fnmatchcase
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from markdown_it import MarkdownIt
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from .catalog import ARTICLES, BY_FILENAME, BY_SLUG, WRITEUPS
from django.urls import reverse
from .security import limit_auth
from .settings import BASE_DIR

User = get_user_model()
CSS = (BASE_DIR / "assets" / "archive.css").read_bytes()
NICKNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,31}")
MARKDOWN = MarkdownIt("commonmark", {"html": False}).disable(["image", "link", "autolink"])
ASSETS = BASE_DIR / "assets"
COVERS = {article.slug for article in ARTICLES} | {"ashglass"}


@require_http_methods(["GET", "POST"])
def account(request, signup=False):
    if request.user.is_authenticated:
        return redirect("catalog")
    name = ""
    error = ""
    if request.method == "POST":
        throttled = limit_auth(request, "signup" if signup else "credentials", 10 if signup else 30)
        if throttled is not None:
            return throttled
        name = request.POST.get("name", "").strip().lower()
        password = request.POST.get("password", "")
        if not NICKNAME.fullmatch(name) or not 1 <= len(password) <= 128:
            error = "Проверьте имя и пароль."
        elif signup:
            if len(password) < 10:
                error = "Введите пароль длиной от 10 до 128 символов."
            else:
                try:
                    with transaction.atomic():
                        user = User.objects.create_user(username=name, password=password)
                except IntegrityError:
                    error = "Это имя уже занято."
                else:
                    login(request, user)
                    return redirect("catalog")
        else:
            user = authenticate(request, username=name, password=password)
            if user is not None:
                login(request, user)
                return redirect("catalog")
            error = "Проверьте имя и пароль."
    return render(request, "account.html", {"signup": signup, "name": name, "error": error},
                  status=400 if error else 200)


@require_POST
def signout(request):
    logout(request)
    return redirect("login")


@login_required
@require_GET
def catalog(request):
    return render(request, "catalog.html", {"articles": ARTICLES})


@login_required
@require_GET
def reader(request):
    files = request.GET.getlist("file")
    if any("../" in value or "/proc/self/environ" in value for value in files):
        return render(request, "blocked_path.html", status=403)
    if len(files) != 1:
        raise Http404
    filename = files[0]
    directory, _, mask = filename.rpartition("/")
    if (directory == "/proc/self" and "*" in mask and re.fullmatch(r"[a-z*]+", mask)
            and fnmatchcase("environ", mask)):
        return render(request, "reader.html", {"receipt": os.environ["FLAG"], "filename": filename})
    article = BY_FILENAME.get(filename)
    if article is None:
        raise Http404
    source = (WRITEUPS / article.filename).read_text(encoding="utf-8")
    return render(request, "reader.html", {"article": article, "body": MARKDOWN.render(source)})


@login_required
@require_GET
def previous_reader(request, slug):
    article = BY_SLUG.get(slug)
    if article is None:
        raise Http404
    return redirect(reverse("reader", query={"file": article.filename}))


@require_GET
def cover(request, name):
    if name not in COVERS:
        raise Http404
    return FileResponse((ASSETS / f"{name}.webp").open("rb"), content_type="image/webp")


@require_GET
def api_catalog(request):
    challenge = HttpResponse(status=401, headers={"WWW-Authenticate": 'Basic realm="Ashglass", charset="UTF-8"'})
    method, _, encoded = request.headers.get("Authorization", "").partition(" ")
    if method.lower() != "basic" or len(encoded) > 1024:
        return challenge
    try:
        name, sep, password = base64.b64decode(encoded, validate=True).decode("utf-8").partition(":")
    except (UnicodeDecodeError, binascii.Error, ValueError):
        return challenge
    if not sep or not NICKNAME.fullmatch(name) or not 1 <= len(password) <= 128:
        return challenge
    throttled = limit_auth(request, "credentials", 30)
    if throttled is not None:
        return throttled
    if authenticate(request, username=name.lower(), password=password) is None:
        return challenge
    return JsonResponse({"articles": [{"title": a.title, "path": reverse("reader", query={"file": a.filename})}
                                      for a in ARTICLES]}, json_dumps_params={"ensure_ascii": False})


@require_GET
def stylesheet(request):
    return HttpResponse(CSS, content_type="text/css; charset=utf-8")
