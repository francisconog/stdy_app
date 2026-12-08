"""Brands: the host picks a name, logo and palette, and which decks the catalog lists. A brand is never an
access rule: grants and `visible_to` still decide who sees a deck (docs/security.md)."""
import json
import re
from io import BytesIO
from unittest.mock import ANY

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from audit.models import Event, Kind
from brands import colors
from brands.models import Brand
from content.models import AccessGrant, ExamEdition
from tests.test_access import client_for, deck, world  # noqa: F401  (world is a fixture)

pytestmark = pytest.mark.django_db
AMANDA = {"accent": "#8c1b28", "accent_dark": "#c4a77d", "topbar": "#4c1c24"}


def brand(host: str, owner=None, **palette) -> Brand:
    b = Brand(host=host, name=host.split(".")[0].title(), **(palette or AMANDA))
    b.full_clean()
    b.save()
    if owner:
        b.owners.add(owner)
    return b


def on(host: str, user=None) -> Client:
    c = Client(HTTP_HOST=host)
    if user:
        c.force_login(user)
    return c


def png(size=(4, 2)) -> SimpleUploadedFile:
    out = BytesIO()
    Image.new("RGBA", size, (140, 27, 40, 255)).save(out, "PNG")
    return SimpleUploadedFile("logo.png", out.getvalue(), content_type="image/png")


def test_palette_must_stay_readable():
    assert colors.problems(**AMANDA) == {}
    assert set(colors.problems("#c4a77d", "#c4a77d", "#4c1c24")) == {"accent"}  # tan links on white
    assert set(colors.problems("#8c1b28", "#8c1b28", "#4c1c24")) == {"accent_dark"}  # burgundy on charcoal
    assert set(colors.problems("red", "#c4a77d", "#4c1c24")) == {"accent"}
    with pytest.raises(ValidationError):
        Brand(host="x.localhost", name="X", accent="#c4a77d", accent_dark="#c4a77d", topbar="#4c1c24").full_clean()
    with pytest.raises(ValidationError):
        Brand(host="X.localhost:5173", name="X", **AMANDA).full_clean()  # a host, not a URL


def test_palette_derives_readable_text():
    p = colors.palette(**AMANDA)
    assert p["--brand-light-accent"] == "#8c1b28" and p["--brand-dark-accent"] == "#c4a77d"
    assert p["--brand-light-accent-contrast"] == colors.LIGHT_TEXT  # light text on burgundy
    assert p["--brand-dark-accent-contrast"] == colors.DARK_TEXT  # dark text on tan
    assert p["--brand-topbar-text"] == colors.LIGHT_TEXT and p["--brand-topbar-highlight"] == "#c4a77d"
    assert all(k.startswith("--brand-") for k in p)


def test_brand_endpoint_is_public_and_follows_the_host(world, settings, tmp_path):
    users, _, _ = world
    b = brand("ana.localhost", users["ana"])
    platform = on("localhost").get("/api/brand").json()
    assert platform == {"name": "stdy", "logo_url": None, "logo_dark_url": None, "palette": {},
                        "icon_url": "/api/brand/icon"}
    mine = on("ana.localhost:5173").get("/api/brand").json()  # the port doesn't matter
    assert mine["name"] == "Ana" and mine["logo_url"] is None and mine["palette"] == b.palette()
    assert on("ana.localhost").get("/api/brand/logo").status_code == 404  # no logo yet

    b.logo = png()
    b.save()
    mine = on("ana.localhost").get("/api/brand").json()
    assert mine["logo_url"].startswith("/api/brand/logo?v=")
    logo = on("ana.localhost").get(mine["logo_url"])
    assert logo.status_code == 200 and logo["Cache-Control"].startswith("public")
    assert "sandbox" in logo["Content-Security-Policy"]
    assert on("localhost").get("/api/brand/logo").status_code == 404
    assert mine["logo_dark_url"] is None and on("ana.localhost").get("/api/brand/logo-dark").status_code == 404

    b.logo_dark = png()
    b.save()
    mine = on("ana.localhost").get("/api/brand").json()
    assert mine["logo_dark_url"].startswith("/api/brand/logo-dark?v=")
    dark = on("ana.localhost").get(mine["logo_dark_url"])
    assert dark.status_code == 200 and "sandbox" in dark["Content-Security-Policy"]


def test_the_top_bar_is_always_dark_and_the_dark_logo_needs_the_logo(world):
    for light in ("#f1f1f1", "#c4a77d", "#a8c5e0"):  # the top bar shows the logo for dark backgrounds
        assert "topbar" in colors.problems("#8c1b28", "#c4a77d", light)
    only_dark = Brand(host="cia.localhost", name="Cia", logo_dark=png(), **AMANDA)
    with pytest.raises(ValidationError) as error:
        only_dark.full_clean()  # the version for dark backgrounds needs the logo itself
    assert set(error.value.message_dict) == {"logo_dark"}


def test_logo_must_be_a_small_image(world):
    b = Brand(host="ana.localhost", name="Ana", logo=SimpleUploadedFile("logo.svg", b"<svg/>"), **AMANDA)
    with pytest.raises(ValidationError) as error:
        b.full_clean()
    assert "logo" in error.value.message_dict


def test_decks_take_their_owners_brand(world):
    users, decks, _ = world
    b = brand("ana.localhost", users["ana"])
    assert ExamEdition.objects.get(pk=decks["ana"].pk).brand == b  # existing decks join when the owner is added
    assert ExamEdition.objects.get(pk=decks["bia"].pk).brand is None
    new = deck(decks["ana"].exam, "processo", users["ana"])
    assert new.brand == b  # new decks too
    brand("ana2.localhost", users["ana"])
    assert deck(decks["ana"].exam, "outro", users["ana"]).brand is None  # two brands: an admin picks


def test_the_host_filters_the_catalog(world):
    users, decks, _ = world
    stu = users["stu"]
    for name in ("ana", "bia"):
        AccessGrant.objects.create(user=stu, edition=decks[name], granted_by=users["admin"])
    brand("ana.localhost", users["ana"])
    brand("bia.localhost", users["bia"])

    def listed(host):
        c = on(host, stu)
        decks_ = {d["edition"] for d in c.get("/api/study/decks").json()}
        exams = {e["edition"] for x in c.get("/api/exams").json() for e in x["editions"]}
        questions = {q["uid"].split("-")[1] for q in c.get("/api/questions").json()["items"]}
        assert decks_ == exams == questions
        return decks_

    assert listed("localhost") == {"penal", "civil"}  # the platform's host: everything the student may see
    assert listed("ana.localhost") == {"penal"}
    assert listed("bia.localhost") == {"civil"}


def test_a_brand_is_not_an_access_rule(world):
    users, decks, _ = world
    stu = users["stu"]
    brand("ana.localhost", users["ana"])
    AccessGrant.objects.create(user=stu, edition=decks["bia"], granted_by=users["admin"])
    c = on("ana.localhost", stu)
    assert c.get("/api/study/decks").json() == []  # no grant for ana's deck: her host lists nothing
    other = decks["bia"].questions.first()
    assert c.get(f"/api/questions/{other.uid}").status_code == 200  # another brand's deck: still opens by URL
    mine = decks["ana"].questions.first()
    assert c.get(f"/api/questions/{mine.uid}").status_code == 404  # the brand's own deck: still needs a grant


def test_a_session_keeps_to_its_hosts_brand(world):
    users, decks, _ = world
    stu = users["stu"]
    for name in ("ana", "bia"):
        AccessGrant.objects.create(user=stu, edition=decks[name], granted_by=users["admin"])
    brand("ana.localhost", users["ana"])
    c = on("ana.localhost", stu)
    session = c.post("/api/study/sessions", json.dumps({"filters": {"type": "flashcard"}}),
                     content_type="application/json").json()
    assert "brand" not in session["filters"]
    seen = set()
    for _ in range(3):
        nxt = c.get(f"/api/study/sessions/{session['id']}/next").json()
        if not nxt.get("uid"):
            break
        seen.add(nxt["uid"].split("-")[1])
        c.post(f"/api/study/sessions/{session['id']}/skip", json.dumps({"uid": nxt["uid"]}),
               content_type="application/json")
    assert seen == {"penal"}
    overview = c.get("/api/study/overview?type=flashcard").json()
    assert overview["questions"] == 2  # ana's two cards, not bia's


def test_owners_edit_their_brand_in_the_teachers_area(world):
    """Its teachers edit the name, logos and colors (its host and teachers stay with the admins); admins edit every
    brand; anyone else's brand is a 404, and a student has no brands page."""
    users, _, _ = world
    mine, theirs = brand("ana.localhost", users["ana"]), brand("bia.localhost", users["bia"])
    ana = client_for(users["ana"])
    assert Client().get("/api/teaching/brands").status_code == 401
    assert client_for(users["stu"]).get("/api/teaching/brands").status_code == 403
    assert client_for(users["stu"]).post("/api/teaching/brands/palette", json.dumps(AMANDA),
                                         content_type="application/json").status_code == 403
    assert [b["host"] for b in ana.get("/api/teaching/brands").json()] == ["ana.localhost"]
    assert {b["host"] for b in client_for(users["admin"]).get("/api/teaching/brands").json()} ==         {"ana.localhost", "bia.localhost"}
    form = {"name": "Ana Palácio", **AMANDA}
    assert ana.post(f"/api/teaching/brands/{theirs.pk}", form).status_code == 404
    assert client_for(users["stu"]).post(f"/api/teaching/brands/{mine.pk}", form).status_code == 404
    assert ana.get(f"/api/teaching/brands/{theirs.pk}/logo").status_code == 404

    # the preview: the palette and what's unreadable, nothing saved
    check = ana.post("/api/teaching/brands/palette", json.dumps({**AMANDA, "accent": "#C4A77D"}),
                     content_type="application/json").json()
    assert set(check["problems"]) == {"accent"} and check["palette"]["--brand-light-accent"] == "#c4a77d"
    assert ana.post("/api/teaching/brands/palette", json.dumps({**AMANDA, "topbar": "wine"}),
                    content_type="application/json").json() == {"palette": {}, "problems": {"topbar": ANY}}

    saved = ana.post(f"/api/teaching/brands/{mine.pk}", {**form, "accent": "#7A1E2C", "logo": png()})
    assert saved.status_code == 200, saved.content
    body = saved.json()
    assert (body["name"], body["accent"], body["host"]) == ("Ana Palácio", "#7a1e2c", "ana.localhost")
    assert ana.get(body["logo_url"]).status_code == 200 and body["logo_dark_url"] is None
    assert on("ana.localhost").get("/api/brand").json()["name"] == "Ana Palácio"  # the host wears it at once
    event = Event.objects.get(kind=Kind.BRAND_CHANGED)
    assert event.username == "ana" and set(event.detail["changed"]) == {"name", "accent", "logo"}

    refused = ana.post(f"/api/teaching/brands/{mine.pk}", {**form, "accent": "#c4a77d", "name": "",
                                                          "logo_dark": SimpleUploadedFile("x.png", b"not an image")})
    assert refused.status_code == 422 and set(refused.json()["fields"]) == {"accent", "name", "logo_dark"}
    mine.refresh_from_db()
    assert mine.name == "Ana Palácio" and not mine.logo_dark  # nothing saved
    only_dark = ana.post(f"/api/teaching/brands/{mine.pk}", {**form, "remove_logo": "true", "logo_dark": png()})
    assert set(only_dark.json()["fields"]) == {"logo_dark"}  # the dark version needs the logo itself
    removed = client_for(users["admin"]).post(f"/api/teaching/brands/{mine.pk}", {**form, "remove_logo": "true"})
    assert removed.status_code == 200 and removed.json()["logo_url"] is None
    mine.refresh_from_db()
    assert list(mine.owners.all()) == [users["ana"]] and Event.objects.filter(kind=Kind.BRAND_CHANGED).count() == 2


def test_every_host_has_an_icon_and_a_manifest(world):
    """The tab and the home screen wear the host's brand: the icon uploaded, or its initial drawn on its top bar's
    color (the platform's on its own host); the manifest installs the brand's app."""
    users, _, _ = world

    def drawn(host):
        response = on(host).get("/api/brand/icon")
        assert response.status_code == 200 and response["Content-Type"] == "image/png"
        assert "sandbox" in response["Content-Security-Policy"]
        return Image.open(BytesIO(response.content)).convert("RGB")

    assert drawn("localhost").size == (512, 512) and drawn("localhost").getpixel((0, 0)) == (0x4c, 0x1c, 0x24)
    b = brand("ana.localhost", users["ana"], accent="#1d4ed8", accent_dark="#93c5fd", topbar="#1e3a8a")
    ana = drawn("ana.localhost")
    assert ana.getpixel((0, 0)) == (0x1e, 0x3a, 0x8a)  # its top bar's color, behind the letter
    assert len(ana.getcolors(maxcolors=1 << 16)) > 2  # the letter is drawn (smoothed edges)
    platform = on("localhost").get("/api/brand/manifest")
    assert platform["Content-Type"] == "application/manifest+json"
    assert platform.json()["name"] == "stdy" and platform.json()["theme_color"] == "#4c1c24"
    manifest = on("ana.localhost").get("/api/brand/manifest").json()
    assert (manifest["name"], manifest["display"], manifest["start_url"], manifest["theme_color"]) ==         ("Ana", "standalone", "/", "#1e3a8a")
    assert [(i["sizes"], i["purpose"]) for i in manifest["icons"]] == [("512x512", "any"), ("512x512", "maskable")]
    assert manifest["icons"][0]["src"] == on("ana.localhost").get("/api/brand").json()["icon_url"]

    for size, error in (((300, 200), "square"), ((64, 64), "192")):
        b.icon = png(size)
        with pytest.raises(ValidationError) as refused:
            b.full_clean()
        assert set(refused.value.message_dict) == {"icon"} and error in refused.value.message_dict["icon"][0]
    b.icon = png((256, 256))
    b.full_clean()
    b.save()
    uploaded = on("ana.localhost").get(on("ana.localhost").get("/api/brand").json()["icon_url"])
    assert uploaded.status_code == 200 and Image.open(BytesIO(b"".join(uploaded.streaming_content))).size == (256, 256)
    icons = on("ana.localhost").get("/api/brand/manifest").json()["icons"]
    assert [(i["sizes"], i["type"], i["purpose"]) for i in icons] == [("256x256", "image/png", "any")]

    # in the teacher's area: uploaded, shown to its teachers only, removed
    teacher = client_for(users["ana"])
    form = {"name": "Ana", "accent": "#1d4ed8", "accent_dark": "#93c5fd", "topbar": "#1e3a8a"}
    assert teacher.get("/api/teaching/brands").json()[0]["icon_url"].startswith(f"/api/teaching/brands/{b.pk}/icon?v=")
    assert client_for(users["bia"]).get(f"/api/teaching/brands/{b.pk}/icon").status_code == 404
    wide = teacher.post(f"/api/teaching/brands/{b.pk}", {**form, "icon": png((300, 200))})
    assert wide.status_code == 422 and set(wide.json()["fields"]) == {"icon"}
    removed = teacher.post(f"/api/teaching/brands/{b.pk}", {**form, "remove_icon": "true"})
    assert removed.status_code == 200 and removed.json()["icon_url"] is None
    assert Event.objects.get(kind=Kind.BRAND_CHANGED).detail["changed"] == ["icon"]
    assert drawn("ana.localhost").getpixel((0, 0)) == (0x1e, 0x3a, 0x8a)  # back to its initial


def test_every_brand_color_is_read_by_the_stylesheet():
    from django.conf import settings

    css = (settings.REPO_DIR / "frontend" / "src" / "styles.css").read_text(encoding="utf-8")
    used = set(re.findall(r"var\((--brand-[\w-]+),", css))
    assert used == set(colors.palette(**AMANDA))  # a property set but never read, or read but never set
