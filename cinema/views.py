from django.contrib import messages
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django.views.decorators.vary import vary_on_headers

from .forms import (
    CardForm,
    CatalogForm,
    FormatForm,
    JoinForm,
    LaunchForm,
    RemoveMemberForm,
    ResultForm,
    RoomForm,
    VoteForm,
    WatchedForm,
)
from .models import Room, Title, Viewer
from .services import rooms, telegram
from .services.catalog import browse_titles, homepage_catalog
from .services.images import find_image
from .services.invites import invitation
from .services.matching import MatchEngine
from .services.recommendations import list_sections, recommendations, watched_ids
from .services.taste import taste_report


def viewer_for(request):
    if key := request.session.get("viewer"):
        if viewer := Viewer.objects.filter(pk=key).first():
            return viewer
    viewer = Viewer.objects.create()
    request.session["viewer"] = str(viewer.pk)
    return viewer


@require_safe
def home(request):
    recent = (
        Room.objects.filter(
            members__viewer_id=request.session.get("viewer"), members__removed_at__isnull=True
        )
        .exclude(state=Room.State.DONE)
        .order_by("-created_at")
        .first()
    )
    return render(
        request,
        "cinema/home.html",
        {
            "recent": recent,
            "watched_ids": watched_ids(request.session.get("viewer")),
            **homepage_catalog(),
        },
    )


@require_safe
@never_cache
@vary_on_headers("X-Requested-With")
def title_detail(request, pk):
    if pk > 2**63 - 1:
        raise Http404
    item = get_object_or_404(Title.listed.prefetch_related("genres"), pk=pk)
    viewer = request.session.get("viewer")
    watched = bool(viewer and item.watched_by.filter(pk=viewer).exists())
    modal = request.headers.get("X-Requested-With") == "XMLHttpRequest"
    template = "cinema/details.html" if modal else "cinema/title.html"
    return render(request, template, {"item": item, "watched": watched})


@require_safe
def catalog(request):
    form = CatalogForm(request.GET)
    page = None
    if form.is_valid():
        titles = browse_titles(**form.cleaned_data)
        page = Paginator(titles, 24).get_page(request.GET.get("page"))
    return render(
        request,
        "cinema/catalog.html",
        {
            "form": form,
            "page": page,
            "watched_ids": watched_ids(request.session.get("viewer")),
        },
    )


@require_http_methods(["GET", "HEAD", "POST"])
def setup(request, mode=None):
    if mode is not None and mode not in Room.Mode.values:
        raise Http404
    initial = {"name": request.session.get("display_name", "")}
    selection = FormatForm(request.GET)
    if selection.is_valid() and selection.cleaned_data["kind"]:
        initial["media_type"] = selection.cleaned_data["kind"]
    form = RoomForm(
        request.POST if request.method == "POST" else None,
        mode=mode,
        initial=initial,
    )
    if form.is_valid():
        try:
            created = rooms.create(
                viewer_for(request), form.cleaned_data["mode"], form.cleaned_data
            )
        except rooms.RoomError as error:
            form.add_error(None, str(error))
        else:
            return redirect("room", code=created.code)
    return render(
        request,
        "cinema/setup.html",
        {"form": form, "has_data": Title.listed.exists()},
    )


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def room(request, code):
    current = get_object_or_404(Room, code=code)
    member = current.members.filter(viewer_id=request.session.get("viewer")).first()
    if member and member.removed_at:
        return render(request, "cinema/join.html", {"room": current, "removed": True})
    if not member:
        form = JoinForm(
            request.POST if request.method == "POST" else None,
            initial={"name": request.session.get("display_name", "")},
        )
        if form.is_valid():
            try:
                rooms.join(code, viewer_for(request), form.cleaned_data["name"])
            except rooms.RoomError as error:
                form.add_error(None, str(error))
            else:
                return redirect("room", code=code)
        return render(
            request,
            "cinema/join.html",
            {"room": current, "form": form, "open": rooms.can_join(current)},
        )
    context = {
        "room": current,
        "owner": member.viewer_id == current.owner_id,
        "member": member,
        **rooms.progress(current),
    }
    if current.state == Room.State.LOBBY:
        url = request.build_absolute_uri(reverse("room", args=[code]))
        context.update(invitation(url, code))
    elif current.state == Room.State.ACTIVE:
        context.update(rooms.current_card(current, member, request.GET.get("edit") == "1"))
    elif current.mode == Room.Mode.SOLO:
        context.update(recommendations(member.viewer, current.media_type))
    else:
        engine = MatchEngine(current)
        context["results"] = engine.rank()
        context["pairs"] = engine.compatibility(context["members"])
    return render(request, "cinema/room.html", context)


@require_safe
@never_cache
def progress(request, code):
    current = get_object_or_404(
        Room,
        code=code,
        members__viewer_id=request.session.get("viewer"),
        members__removed_at__isnull=True,
    )
    status = rooms.progress(current)
    return JsonResponse(
        {
            "revision": status["revision"],
            "answers": {m.pk: m.answered for m in status["members"]},
            "finished": status["finished"],
        }
    )


@require_POST
def action(request, code, operation):
    handlers = {
        "start": (None, rooms.start),
        "remove": (RemoveMemberForm, rooms.remove_member),
        "vote": (VoteForm, rooms.vote),
        "watched": (CardForm, rooms.skip_watched),
        "result": (ResultForm, rooms.change_result),
    }
    if operation not in handlers:
        raise Http404
    form_class, handler = handlers[operation]
    form = form_class(request.POST) if form_class else None
    if form and not form.is_valid():
        return HttpResponseBadRequest("Некорректные данные.")
    viewer = get_object_or_404(Viewer, pk=request.session.get("viewer"))
    try:
        handler(code, viewer, **(form.cleaned_data if form else {}))
    except rooms.RoomError as error:
        messages.error(request, str(error))
    return redirect("room", code=code)


@require_safe
@never_cache
def taste(request):
    form = FormatForm(request.GET)
    if not form.is_valid():
        return HttpResponseBadRequest("Неизвестный формат")
    kind = form.cleaned_data["kind"]
    report = taste_report(request.session.get("viewer"), kind)
    return render(request, "cinema/taste.html", {"kind": kind, **report})


@require_POST
def set_watched(request, pk):
    form = WatchedForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Некорректная отметка.")
    title = get_object_or_404(Title.listed, pk=pk)
    viewer = viewer_for(request)
    if form.cleaned_data["action"] == "add":
        viewer.watched.add(title)
        messages.success(request, f"«{title.name}» теперь в просмотренных.")
    else:
        viewer.watched.remove(title)
        messages.success(request, f"Сняли отметку с «{title.name}».")
    return redirect(form.cleaned_data["back"] or "list")


@require_safe
@never_cache
def watchlist(request):
    viewer = Viewer.objects.filter(pk=request.session.get("viewer")).first()
    return render(
        request,
        "cinema/list.html",
        {
            **list_sections(viewer),
            "history": Paginator(
                Room.objects.filter(
                    members__viewer=viewer, members__removed_at__isnull=True
                ).order_by("-created_at", "-pk")
                if viewer
                else Room.objects.none(),
                10,
            ).get_page(request.GET.get("page")),
        },
    )


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def telegram_launch(request):
    if not telegram.enabled():
        raise Http404
    form = LaunchForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        name, code, user_id = form.cleaned_data["init_data"]
        if request.session.get("telegram_user") not in (None, user_id):
            request.session.flush()
        request.session["telegram_user"] = user_id
        request.session["display_name"] = name
        if code:
            return redirect("room", code=code)
        return redirect("home")
    return render(request, "cinema/telegram.html", {"form": form})


@require_safe
def artwork(request, size, filename):
    file = find_image(size, filename)
    if file is None:
        raise Http404
    try:
        response = FileResponse(file.open("rb"))
    except FileNotFoundError as error:
        raise Http404 from error
    response["Cache-Control"] = "public, max-age=604800"
    return response
