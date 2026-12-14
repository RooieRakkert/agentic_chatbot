import pytest

from knowledge_platform.domains.plugins import Registry, UnknownPluginError


class Upper:
    def run(self, text: str) -> str:
        return text.upper()


def test_register_and_create() -> None:
    registry: Registry[Upper] = Registry("transformer")
    registry.register("upper", Upper)
    assert registry.create("upper").run("a") == "A"
    assert registry.names() == ["upper"]


def test_unknown_name_lists_known_plugins() -> None:
    registry: Registry[Upper] = Registry("transformer")
    registry.register("upper", Upper)
    with pytest.raises(
        UnknownPluginError, match=r"unknown transformer 'lower' \(registered: upper\)"
    ):
        registry.create("lower")


def test_duplicate_registration_is_an_error() -> None:
    registry: Registry[Upper] = Registry("transformer")
    registry.register("upper", Upper)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("upper", Upper)
