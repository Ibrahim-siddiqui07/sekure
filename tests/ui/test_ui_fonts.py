import pytest

from sekure.ui import fonts

from .conftest import FakeFontServer

REAL_OPEN = fonts._open  # captured before the autouse no-network guard replaces it


@pytest.mark.parametrize("stack,family,reason", [
    (["calSans", "calSans Fallback", "system-ui", "sans-serif"], "Cal Sans", "free"),
    (["Inter Display", "Inter", "sans-serif"], "Inter", "free"),
    (["Helvetica Neue", "Arial", "sans-serif"], "Inter", "lookalike"),
    (["Proxima Nova", "sans-serif"], "Montserrat", "lookalike"),
    (["SF Mono", "Menlo", "monospace"], "JetBrains Mono", "lookalike"),
    (["Georgia", "serif"], "Gelasio", "lookalike"),
])
def test_choose_by_name(stack, family, reason):
    choice = fonts.choose(stack)
    assert (choice.family, choice.reason) == (family, reason)
    assert choice.licence in ("OFL-1.1", "Apache-2.0")


def test_choose_by_metrics_stays_in_category():
    sans = fonts.choose(["Mystery Grotesk", "sans-serif"], [17.3, 0.53, 0.71])
    assert sans.reason == "metrics" and fonts.FREE_FONTS[sans.family][1] == "sans-serif"
    serif = fonts.choose(["Mystery Text", "serif"], [16.77, 0.485, 0.69])
    assert (serif.family, serif.category) == ("Gelasio", "serif")
    mono = fonts.choose(["Mystery Mono", "monospace"], [19.8, 0.55, 0.73])
    assert mono.family == "JetBrains Mono"


def test_choose_gives_up_without_names_or_metrics():
    assert fonts.choose(["system-ui", "sans-serif"]).reason == "none"
    assert fonts.choose(["Mystery"], None).family is None
    assert fonts.choose(["Mystery"], [0, 0, 0]).family is None


def test_table_is_consistent():
    for name, (licence, category, metrics) in fonts.FREE_FONTS.items():
        assert licence in ("OFL-1.1", "Apache-2.0") and category in ("sans-serif", "serif", "monospace")
        assert len(metrics) == 3 and all(m > 0 for m in metrics), name
    for target in fonts.LOOKALIKES.values():
        assert target in fonts.FREE_FONTS, target


def test_latin_faces_keeps_only_latin_gstatic_urls():
    assert fonts.latin_faces(GOOGLE) == [(400, "https://fonts.gstatic.com/s/inter/lat400.woff2"),
                                         (700, "https://fonts.gstatic.com/s/inter/lat700.woff2")]
    assert fonts.latin_faces("@font-face{src:url(javascript:alert(1));unicode-range:U+0000-00FF}") == []


GOOGLE = FakeFontServer().css


def test_fetch_downloads_once_into_dest(tmp_path):
    server = FakeFontServer()
    faces = fonts.fetch("Inter", tmp_path / "fonts", opener=server)
    assert [(w, p.name, k) for w, p, k in faces] == [(400, "inter-400.woff2", "woff2"), (700, "inter-700.woff2", "woff2")]
    assert server.urls[0] == "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap"
    again = fonts.fetch("Inter", tmp_path / "fonts", opener=server)
    assert len(server.urls) == 3 and [w for w, _, _ in again] == [400, 700]


def test_fetch_refuses_unknown_families_and_bad_payloads(tmp_path):
    with pytest.raises(fonts.FontError, match="not in the free font table"):
        fonts.fetch("calSans", tmp_path, opener=FakeFontServer())
    with pytest.raises(fonts.FontError, match="no Latin faces"):
        fonts.fetch("Inter", tmp_path / "a", opener=FakeFontServer(css_text="body{}"))

    def html(url, timeout, limit):
        return GOOGLE.encode() if "googleapis" in url else b"<html>"

    with pytest.raises(fonts.FontError, match="not a font file"):
        fonts.fetch("Inter", tmp_path / "b", opener=html)


def test_default_opener_errors_become_font_errors(monkeypatch):
    import urllib.request

    def boom(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(fonts.FontError, match="offline"):
        REAL_OPEN("https://fonts.googleapis.com/css2?family=Inter", 1, 10)

    class Big:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"x" * n

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Big())
    with pytest.raises(fonts.FontError, match="larger than 10 bytes"):
        REAL_OPEN("https://fonts.googleapis.com/css2?family=Inter", 1, 10)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: type("R", (Big,), {"read": lambda s, n: b"ok"})())
    assert REAL_OPEN("https://fonts.googleapis.com/css2?family=Inter", 1, 10) == b"ok"


def test_font_face_css_uses_local_file_urls(tmp_path):
    path = tmp_path / "inter-400.woff2"
    text = fonts.font_face_css("Inter", [(400, path, "woff2")])
    assert text.startswith('@font-face { font-family: "Inter"; font-style: normal; font-weight: 400;')
    assert f'url("{path.resolve().as_uri()}") format("woff2")' in text


def test_cache_never_mixes_families_that_share_a_prefix(tmp_path):
    dest = tmp_path / "fonts"
    fonts.fetch("Geist Mono", dest, opener=FakeFontServer())
    faces = fonts.fetch("Geist", dest, opener=FakeFontServer())
    assert sorted(p.name for _, p, _ in faces) == ["geist-400.woff2", "geist-700.woff2"]
    again = fonts.fetch("Geist", dest, opener=FakeFontServer())
    assert sorted(p.name for _, p, _ in again) == ["geist-400.woff2", "geist-700.woff2"]
