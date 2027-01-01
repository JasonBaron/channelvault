"""Keep the release documentation and Linux dependency inputs in sync."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
HELP = ROOT / "docs/help"


def test_help_covers_navigation():
    routes = (ROOT / "frontend/src/main.tsx").read_text()
    pages = {
        "login": ["Login"],
        "overview": ["Home", "Overview", "SettingsDashboard"],
        "channels": ["Channels", "Channel", "ChannelVideo", "ChannelStream",
                     "ChannelShorts", "ChannelPlaylist", "ChannelAbout"],
        "playlists": ["Playlists", "Playlist"],
        "player": ["Video"],
        "support": ["About"],
        "library": ["Library"],
        "search": ["Search"],
        "processing": ["Processing"],
        "downloads": ["Downloads"],
        "jobs": ["Jobs"],
        "user": ["SettingsUser"],
        "application": ["SettingsApplication"],
        "actions": ["SettingsActions"],
        "scheduling": ["SettingsScheduling"],
    }
    assert set(re.findall(r"path: Routes\.(\w+)", routes)) == {
        name for names in pages.values() for name in names
    }
    index = (HELP / "README.md").read_text()
    for page in pages:
        assert f"]({page}.md)" in index
        assert (HELP / f"{page}.md").is_file()


@pytest.mark.parametrize("doc", sorted(HELP.glob("*.md")) + [ROOT / "README.md"])
def test_help_links(doc):
    for target in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
        link = urlsplit(target)
        if link.scheme or link.netloc:
            continue
        path = (doc.parent / unquote(link.path)).resolve() if link.path else doc
        assert path.is_relative_to(ROOT) and path.is_file(), target
        if link.fragment:
            assert link.fragment in anchors_for(path), (doc, target)


def anchors_for(path, pattern=r"^#+ (.+)$"):
    headings = re.findall(pattern, path.read_text(), re.MULTILINE)
    return {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}


def test_contextual_help_destinations():
    """Changing a guide heading should flag broken links in the UI."""
    src = ROOT / "frontend/src"
    sections = set()
    for component in src.rglob("*.tsx"):
        for attrs in re.findall(r"<HelpLink\b([^>]*)>", component.read_text()):
            topic = re.search(r'topic="([a-zA-Z]+)"', attrs)
            if not topic:
                # PageHelp uses the route mapping, covered by the browser tests.
                assert 'topic={topic} sidebar' in attrs, component
                continue
            guide = HELP / (topic[1] + ".md")
            assert guide.is_file(), (component, guide)
            section = re.search(r'section="([^"]+)"', attrs)
            if section:
                assert section[1] in anchors_for(guide), (component, section[1])
                sections.add((topic[1], section[1]))
    for topic in ("application", "user", "actions", "scheduling"):
        assert anchors_for(HELP / (topic + ".md"), r"^## (.+)$") == {
            anchor for page, anchor in sections if page == topic
        }


def requirements(path):
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith(("#", "-r ", " ")):
            yield Requirement(line.removesuffix(" \\"))


@pytest.mark.parametrize("kind", ["runtime", "ci"])
def test_linux_lock_matches_inputs(kind):
    files = [ROOT / "backend/requirements.txt"]
    if kind == "ci":
        files.append(ROOT / "requirements-dev.txt")
    lock = ROOT / "requirements" / f"{kind}.lock"
    pins = {canonicalize_name(r.name): r for r in requirements(lock)}
    for path in files:
        for direct in requirements(path):
            locked = pins[canonicalize_name(direct.name)]
            assert direct.url == locked.url
            assert direct.specifier == locked.specifier
    for entry in lock.read_text().split("\n"):
        if entry.startswith("    --hash="):
            assert re.fullmatch(r"    --hash=sha256:[0-9a-f]{64}", entry.removesuffix(" \\"))
    assert len(pins) == len(re.findall(r"^\S.*\n    --hash=sha256:", lock.read_text(), re.M))
