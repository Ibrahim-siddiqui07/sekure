import pytest

from sekure.ui import fonts

from .conftest import LICENCE_TEXT as LICENCE, FakeFontServer

REAL_OPEN = fonts._open  # captured before the autouse no-network guard replaces it


@pytest.mark.parametrize("stack,family,reason", [
    (["calSans", "calSans Fallback", "system-ui", "sans-serif"], "Cal Sans", "free"),
    (["Inter Display", "Inter", "sans-serif"], "Inter Display", "free"),
    (["Inter", "sans-serif"], "Inter", "free"),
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
    assert server.urls[-1] == fonts.licence_url("Inter")
    assert (tmp_path / "fonts" / "inter-LICENSE.txt").read_text().startswith("Copyright 2020")
    again = fonts.fetch("Inter", tmp_path / "fonts", opener=server)
    assert len(server.urls) == 4 and [w for w, _, _ in again] == [400, 700]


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
        headers: dict = {}

        def geturl(self):
            return "https://fonts.googleapis.com/css2?family=Inter"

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


# ---------- choosing the cut by measurement ----------

CAL_REFERENCE = [  # the cal.com reference's calSans styles at 1440 (UI-2 capture): weight, advance, ink, stem, area
    (400, 15.708, 0.2607, 0.0938, 1.0), (500, 16.0188, 0.2898, 0.1146, 3.0), (700, 16.859, 0.3604, 0.1458, 1.0)]


def test_measured_table_covers_every_family_and_weight():
    assert set(fonts.MEASURED) == set(fonts.FREE_FONTS)
    for name, weights in fonts.MEASURED.items():
        assert sorted(weights) == [400, 500, 600, 700], name
        for adv, ink, stem in weights.values():
            assert 10 < adv < 25 and 0.1 < ink < 0.6 and 0.03 < stem < 0.3, name


def test_reference_text_cut_is_found_among_the_official_cuts():
    """cal.com's calSans is a text cut: the official calcom/font release has every cut, and one fits the limits."""
    choice = fonts.choose(["calSans", "calSans Fallback", "system-ui", "sans-serif"], styles=CAL_REFERENCE)
    assert choice.family.startswith("Cal Sans") and choice.family != "Cal Sans"
    assert choice.gap["fits"] and abs(choice.gap["stem"]) <= 0.06 and abs(choice.gap["advance"]) <= 0.02
    assert "Cal Sans cut that measures closest" in choice.note
    assert choice.distance < fonts.distance("Cal Sans", CAL_REFERENCE)


def test_without_the_official_cuts_the_gap_is_named():
    google_only = {n: v for n, v in fonts.FREE_FONTS.items() if n not in fonts.OFFICIAL}
    choice = fonts.choose(["calSans", "sans-serif"], styles=CAL_REFERENCE, pool=google_only)
    assert not choice.gap["fits"] and choice.gap["family"] == choice.family
    assert choice.gap["weight"] in (400, 500, 600, 700) and abs(choice.gap["advance"]) > 0.02


def test_forced_family_and_unknown_force():
    choice = fonts.choose(["calSans", "sans-serif"], styles=CAL_REFERENCE, force="inter tight")
    assert (choice.family, choice.reason) == ("Inter Tight", "forced") and choice.gap is not None
    with pytest.raises(fonts.FontError, match="not in the font table"):
        fonts.choose(["calSans"], styles=CAL_REFERENCE, force="Comic Sans MS")


def test_fit_limits_match_the_gates():
    from sekure.ui import precision
    assert (fonts.FIT_ADVANCE, fonts.FIT_STEM) == (precision.ADVANCE_LIMIT, precision.THICKNESS_LIMIT)


def test_official_cuts_are_pinned_and_open_licensed():
    for family, (repo, stem, metrics) in fonts.OFFICIAL.items():
        commit, licence, licence_file, folder = fonts.OFFICIAL_REPOS[repo]
        assert len(commit) == 40 and licence in fonts.LICENCE_MARKERS and family in fonts.MEASURED
        assert fonts.FREE_FONTS[family][0] == licence
        for weight in fonts.TABLE_WEIGHTS:
            assert fonts.SAFE_OFFICIAL.fullmatch(fonts.official_file_url(family, weight))
    assert len([f for f in fonts.OFFICIAL if f.startswith("Cal Sans")]) >= 40, "every cut, display and text"
    assert fonts.source_url("Cal Sans UI").startswith("https://github.com/calcom/font/tree/")
    assert fonts.source_url("Inter") == "https://fonts.google.com/specimen/Inter"


def test_official_fetch_verifies_the_licence_before_any_font(tmp_path, fake_official_hashes):
    server = FakeFontServer()
    faces = fonts.fetch("Cal Sans UI", tmp_path, opener=server)
    commit = fonts.OFFICIAL_REPOS["calcom/font"][0]
    assert server.urls[0] == f"https://raw.githubusercontent.com/calcom/font/{commit}/OFL.txt"
    assert [w for w, _, _ in faces] == [400, 500, 600, 700]
    assert all(u.startswith(f"https://raw.githubusercontent.com/calcom/font/{commit}/") for u in server.urls)
    assert server.urls[1].endswith("/fonts/calsans-static-full/woff2/CalSansUI-Regular.woff2")
    assert (tmp_path / "cal-sans-ui-LICENSE.txt").read_text().startswith("Copyright")

    def unlicensed(url, timeout, limit):
        if url.endswith(".txt"):
            return b"All rights reserved. " * 20
        return FakeFontServer()(url, timeout, limit)

    with pytest.raises(fonts.FontError, match="licence"):
        fonts.fetch("Cal Sans Text", tmp_path / "x", opener=unlicensed)
    assert not list((tmp_path / "x").glob("*.woff2"))


def test_google_licence_without_the_licence_name_is_not_trusted(tmp_path):
    def odd(url, timeout, limit):
        if url.endswith(".txt"):
            return b"Some other terms apply to this file. " * 10
        return FakeFontServer()(url, timeout, limit)

    fonts.fetch("Inter", tmp_path, opener=odd)
    assert "could not download" in (tmp_path / "inter-LICENSE.txt").read_text()


def test_name_match_kept_when_it_measures_close():
    archivo = [(w, *fonts.MEASURED["Archivo"][w], 1.0) for w in (400, 700)]
    choice = fonts.choose(["Archivo", "sans-serif"], styles=archivo)
    assert (choice.family, choice.reason) == ("Archivo", "free") and choice.distance == 0


def test_measurement_finds_an_unnamed_family():
    barlow = [(500, *fonts.MEASURED["Barlow"][500], 2.0)]
    choice = fonts.choose(["Mystery Grotesk", "sans-serif"], styles=barlow)
    assert (choice.family, choice.reason) == ("Barlow", "measured")


def test_weights_outside_the_table_clamp():
    assert fonts.distance("Inter", [(300, *fonts.MEASURED["Inter"][400], 1.0)]) == 0
    assert fonts.distance("Inter", [(900, *fonts.MEASURED["Inter"][700], 1.0)]) == 0
    assert fonts.distance("Inter", [(650, *fonts.MEASURED["Inter"][700], 1.0)]) == 0


def test_licence_urls_point_at_the_google_fonts_repo():
    assert fonts.licence_url("Inter") == "https://raw.githubusercontent.com/google/fonts/main/ofl/inter/OFL.txt"
    assert fonts.licence_url("Tinos") == "https://raw.githubusercontent.com/google/fonts/main/apache/tinos/LICENSE.txt"


def test_variable_font_file_is_downloaded_once(tmp_path):
    shared = GOOGLE.replace("lat700", "lat400")
    server = FakeFontServer(css_text=shared)
    faces = fonts.fetch("Inter", tmp_path, opener=server)
    assert [w for w, _, _ in faces] == [400, 700]
    assert server.urls.count("https://fonts.gstatic.com/s/inter/lat400.woff2") == 1


def test_licence_failure_writes_a_notice(tmp_path):
    def no_licence(url, timeout, limit):
        if "githubusercontent" in url:
            raise fonts.FontError("404")
        return FakeFontServer()(url, timeout, limit)

    fonts.fetch("Inter", tmp_path, opener=no_licence)
    notice = (tmp_path / "inter-LICENSE.txt").read_text()
    assert "OFL-1.1" in notice and fonts.licence_url("Inter") in notice and "could not download" in notice

    def binary(url, timeout, limit):
        if "githubusercontent" in url:
            return b"\xff\xfe\x00"
        return FakeFontServer()(url, timeout, limit)

    fonts.fetch("Arimo", tmp_path, opener=binary)
    assert "could not download" in (tmp_path / "arimo-LICENSE.txt").read_text()


def test_latin_faces_accept_google_kit_urls():
    kit = ("@font-face{font-weight:400;src:url(https://fonts.gstatic.com/l/font?kit=NGSav5HM-zexu8yXII&skey=68e2&v=v9)"
           " format('woff2');unicode-range:U+0000-00FF}")
    assert fonts.latin_faces(kit) == [(400, "https://fonts.gstatic.com/l/font?kit=NGSav5HM-zexu8yXII&skey=68e2&v=v9")]
    for bad in ("https://fonts.gstatic.com.evil.test/x.woff2", "https://fonts.gstatic.com/x?a=<b>",
                "https://fonts.gstatic.com/../x", "http://fonts.gstatic.com/x.woff2"):
        sheet = f"@font-face{{font-weight:400;src:url({bad});unicode-range:U+0000-00FF}}"
        assert fonts.latin_faces(sheet) == [], bad


def _serve(handler):
    import http.server
    import threading

    server = http.server.HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_open_rejects_a_short_read_against_content_length():
    import http.server

    class Short(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "100000")
            self.end_headers()
            self.wfile.write(b"wOF2" + b"\0" * 6)
            self.wfile.flush()
            self.close_connection = True

        def log_message(self, *a):
            pass

    server = _serve(Short)
    url = f"http://127.0.0.1:{server.server_address[1]}/x.woff2"
    with pytest.raises(fonts.FontError, match="short read|could not fetch"):
        REAL_OPEN(url, 5, fonts.MAX_FONT_BYTES, allowed=lambda u: True)
    server.shutdown()


def test_open_checks_the_final_url_after_redirects():
    import http.server

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"wOF2-from-OTHER-host")

        def log_message(self, *a):
            pass

    other = _serve(Other)

    class Hop(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{other.server_address[1]}/evil")
            self.end_headers()

        def log_message(self, *a):
            pass

    hop = _serve(Hop)
    start = f"http://127.0.0.1:{hop.server_address[1]}/"
    with pytest.raises(fonts.FontError, match="redirected"):
        REAL_OPEN(start + "x.woff2", 5, 1000, allowed=lambda u: u.startswith(start))
    with pytest.raises(fonts.FontError, match="not an allowed"):
        REAL_OPEN("http://fonts.gstatic.com/s/x.woff2", 5, 1000)   # plain http is never allowed
    assert fonts.allowed_url("https://fonts.gstatic.com/s/inter/x.woff2")
    assert fonts.allowed_url(fonts.licence_url("Inter")) and fonts.allowed_url(fonts.official_file_url("Cal Sans UI", 400))
    assert not fonts.allowed_url("https://fonts.gstatic.com.evil.test/x.woff2")
    assert not fonts.allowed_url("https://raw.githubusercontent.com/someone/else/main/x.woff2")
    hop.shutdown()
    other.shutdown()


def test_a_partial_download_never_reaches_the_cache(tmp_path, fake_official_hashes):
    calls = []

    def flaky(url, timeout, limit):
        calls.append(url)
        if url.endswith("SemiBold.woff2"):
            raise fonts.FontError("connection reset")
        return FakeFontServer()(url, timeout, limit)

    with pytest.raises(fonts.FontError, match="connection reset"):
        fonts.fetch("Cal Sans", tmp_path, flaky)
    assert not [p.name for p in tmp_path.iterdir() if not p.name.endswith("LICENSE.txt")]
    faces = fonts.fetch("Cal Sans", tmp_path, FakeFontServer())
    assert [w for w, _, _ in faces] == [400, 500, 600, 700]


def test_official_files_must_match_their_pinned_hashes(tmp_path, fake_official_hashes):
    def tampered(url, timeout, limit):
        if url.endswith("Bold.woff2"):
            return b"wOF2" + b"\1" * 32
        return FakeFontServer()(url, timeout, limit)

    with pytest.raises(fonts.FontError, match="SHA-256"):
        fonts.fetch("Cal Sans UI", tmp_path, tampered)
    assert not list(tmp_path.glob("*.woff2"))

    def other_licence(url, timeout, limit):
        if url.endswith(".txt"):
            return (LICENCE + " (edited)").encode()
        return FakeFontServer()(url, timeout, limit)

    with pytest.raises(fonts.FontError, match="licence"):
        fonts.fetch("Cal Sans UI", tmp_path / "b", other_licence)


def test_every_official_file_and_licence_has_a_pinned_hash():
    for family in fonts.OFFICIAL:
        for weight in fonts.TABLE_WEIGHTS:
            assert len(fonts.pinned_sha256(fonts.official_file_url(family, weight)) or "") == 64, (family, weight)
        assert len(fonts.pinned_sha256(fonts.licence_url(family)) or "") == 64, family


def test_google_licence_needs_the_ofl_identifier_and_no_negation():
    ofl = "Copyright 2020 The Inter Project Authors\nThis Font Software is licensed under the SIL Open Font License, Version 1.1.\n"
    assert fonts.licence_verified(ofl, "OFL-1.1")
    assert not fonts.licence_verified("This font is NOT released under the SIL Open Font License, Version 1.1.", "OFL-1.1")
    assert not fonts.licence_verified("It is not licensed under the SIL Open Font License, Version 1.1.", "OFL-1.1")
    assert not fonts.licence_verified("SIL Open Font License, all rights reserved", "OFL-1.1"), "no version 1.1"
    assert fonts.licence_verified("Apache License\nVersion 2.0, January 2004\n", "Apache-2.0")


def test_a_cached_licence_notice_is_not_reported_as_verified(tmp_path):
    def offline(url, timeout, limit):
        raise fonts.FontError("404")

    assert fonts._fetch_licence("Inter", tmp_path, offline)[1] is False
    assert fonts._fetch_licence("Inter", tmp_path, offline)[1] is False, "the notice is not a licence"
    assert fonts._fetch_licence("Inter", tmp_path, FakeFontServer())[1] is True, "retried and replaced"
    assert fonts.licence_status("Inter", tmp_path) is True
