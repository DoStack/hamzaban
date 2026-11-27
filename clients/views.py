import mimetypes
import re
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import login, views as auth_views
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import translation
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods

from therapy.access import client_only, is_therapist
from therapy.forms import TherapistRegistrationForm
from therapy.services import public_profile
from .forms import ClientRegistrationForm


def data_directory():
    return Path(settings.BASE_DIR) / "data"


PROJECT_NAMES = {"hamzaban": "هم‌زبان"}
DOCUMENT_NAMES = {
    "Hamzaban_roadmap_v1.html": "نقشه راه",
    "Hamzaban_startup_master_plan.html": "برنامه اصلی",
}
PINNED_SECTIONS = (
    ("هم‌زبان", ("Hamzaban_roadmap_v1.html",)),
    ("برنامه استارتاپ", ("Hamzaban_startup_master_plan.html",)),
)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def html_documents():
    folder = data_directory()
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.glob("*.html") if path.is_file())


def document_title(path):
    if path.name in DOCUMENT_NAMES:
        return DOCUMENT_NAMES[path.name]
    match = _TITLE.search(path.read_text(encoding="utf-8", errors="replace")[:8000])
    title = " ".join(match.group(1).split()) if match else ""
    return title or path.stem.replace("_", " ")


def _section(title, documents):
    return {
        "title": title,
        "count": str(len(documents)).translate(_PERSIAN_DIGITS),
        "documents": documents,
    }


def document_sections():
    docs = {path.name: path for path in html_documents()}
    used = set()
    sections = []
    for title, names in PINNED_SECTIONS:
        documents = []
        for name in names:
            if name not in docs:
                continue
            used.add(name)
            documents.append({"name": name, "title": document_title(docs[name])})
        if documents:
            sections.append(_section(title, documents))
    groups = {}
    for name, path in docs.items():
        if name in used:
            continue
        project = name.split("_", 1)[0]
        groups.setdefault(project, []).append({"name": name, "title": document_title(path)})
    for project, documents in sorted(groups.items(), key=lambda item: item[0].lower()):
        sections.append(_section(PROJECT_NAMES.get(project.lower(), project), documents))
    return sections


def data_file_path(name):
    if not name or "/" in name or "\\" in name or name.startswith("."):
        return None
    folder = data_directory().resolve()
    candidate = (folder / name).resolve()
    if candidate.parent != folder or not candidate.is_file():
        return None
    return candidate


def account_home(user):
    if is_therapist(user):
        return "therapist_home"
    return "client_profile"


@require_GET
def favicon(request):
    return redirect(static("favicon.svg"))


@ensure_csrf_cookie
def render_spa(request, spa_app="site", manifest_app="", page_title="", page_description="", affiliate_share=None):
    return render(
        request,
        "spa.html",
        {
            "spa_app": spa_app,
            "manifest_app": manifest_app,
            "page_title": page_title,
            "page_description": page_description,
            "affiliate_share": affiliate_share,
        },
    )


@require_GET
def home(request):
    return render_spa(request, manifest_app="client")


@require_GET
def affiliate_page(request):
    return render_spa(
        request,
        "site",
        page_title="همکاری در معرفی | هم‌زبان",
        page_description="با معرفی هم‌زبان، از هر جلسه واجد شرایط سهم بگیرید. مقدار پورسانت همان تنظیم فعلی سیستم است.",
    )


@require_GET
def therapist_list(request):
    return render_spa(request, "site")


@require_GET
def therapist_detail(request, slug):
    therapist = public_profile(slug)
    if therapist is None:
        raise Http404("درمانگر پیدا نشد.")
    return render_spa(request, "site")


@client_only
def client_profile(request):
    return render_spa(request, "client")


@login_required
@require_GET
def affiliate_account(request):
    from affiliates.services import ensure_code

    code = ensure_code(request.user)
    share_url = request.build_absolute_uri(
        f"{reverse('affiliate_ref', args=[code.code])}?utm_source=client_app&utm_medium=referral&utm_campaign=affiliate"
    )
    return render_spa(
        request,
        "therapist" if is_therapist(request.user) else "client",
        affiliate_share={"referral_code": code.code, "referral_url": share_url},
    )


@require_GET
def therapist_landing(request):
    return render_spa(request, manifest_app="therapist")


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect(account_home(request.user))

    with translation.override("fa"):
        form = ClientRegistrationForm(request.POST if request.method == "POST" else None)
        if request.method == "POST" and form.is_valid():
            user = form.save()
            from affiliates.services import attribute_referral
            from affiliates.views import take_referral_code

            attribute_referral(
                user,
                take_referral_code(request, request.POST.get("referral_code", "")),
                source="signup",
            )
            login(request, user)
            from affiliates.views import safe_next

            return redirect(safe_next(request.POST.get("next")) or reverse("client_profile"))

        if request.method == "GET":
            return render_spa(request, "site")
        return render(request, "registration/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def therapist_register(request):
    if request.user.is_authenticated:
        return redirect(account_home(request.user))

    with translation.override("fa"):
        form = TherapistRegistrationForm(
            request.POST if request.method == "POST" else None,
            request.FILES if request.method == "POST" else None,
        )
        if request.method == "POST" and form.is_valid():
            login(request, form.save())
            return redirect("therapist_home")

        if request.method == "GET":
            return render_spa(request, "site")
        return render(request, "therapists/register.html", {"form": form})


@require_GET
def data_index(request):
    return render(
        request,
        "admin/data_index.html",
        {**admin.site.each_context(request), "title": "سندها", "sections": document_sections()},
    )


@require_GET
def data_file(request, name):
    path = data_file_path(name)
    if path is None:
        raise Http404("فایل پیدا نشد.")
    content_type = "text/html; charset=utf-8" if path.suffix.lower() == ".html" else mimetypes.guess_type(path.name)[0]
    return FileResponse(path.open("rb"), content_type=content_type or "application/octet-stream")


class HamzabanLoginView(auth_views.LoginView):
    template_name = "registration/login.html"

    def get(self, request, *args, **kwargs):
        app = request.GET.get("app", "")
        return render_spa(request, manifest_app=app if app in {"client", "therapist"} else "")

    def get_default_redirect_url(self):
        return reverse(account_home(self.request.user))
