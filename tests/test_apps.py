from hub_bot.applications.registry import APPS, get_app


def test_postbox_registered() -> None:
    postbox = get_app("postbox")
    assert postbox is not None
    assert postbox in APPS
    assert postbox.title == "Postbox"
    assert postbox.emoji == "📦"
    assert postbox.url == "https://postbox.finpipe.net/"
    assert postbox.about


def test_get_app_nonexistent() -> None:
    assert get_app("nonexistent") is None


def test_app_slugs_are_unique() -> None:
    slugs = [app.slug for app in APPS]
    assert len(slugs) == len(set(slugs))
