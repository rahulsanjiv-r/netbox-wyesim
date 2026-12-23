"""Lightweight NetBox stub harness for local pytest runs when real NetBox is not installed.

When running inside netbox-docker (where real `netbox` and `dcim` are installed),
none of the stubs are registered and tests execute against the real NetBox classes.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from dataclasses import dataclass, field
from typing import Any

import django
from django.conf import settings

_HAS_REAL_NETBOX = importlib.util.find_spec("netbox") is not None
REGISTERED_MODEL_VIEWS: list[tuple[Any, str, str, Any]] = []


def _install_netbox_stubs() -> None:
    if _HAS_REAL_NETBOX:
        return

    # Minimal Django configuration for template rendering and URL reversing
    if not settings.configured:
        settings.configure(
            SECRET_KEY="pytest-only-secret-key",
            DEBUG=True,
            ALLOWED_HOSTS=["*"],
            ROOT_URLCONF="tests.stub_urls",
            INSTALLED_APPS=[
                "django.contrib.auth",
                "django.contrib.contenttypes",
                "django.contrib.sessions",
                "django.contrib.staticfiles",
                "rest_framework",
            ],
            STATIC_URL="/static/",
            TEMPLATES=[
                {
                    "BACKEND": "django.template.backends.django.DjangoTemplates",
                    "DIRS": [],
                    "APP_DIRS": False,
                    "OPTIONS": {
                        "loaders": [
                            "django.template.loaders.filesystem.Loader",
                            (
                                "django.template.loaders.locmem.Loader",
                                {
                                    "generic/object.html": "{% block content %}{% endblock %}",
                                    "base/layout.html": "{% block content %}{% endblock %}",
                                },
                            ),
                        ],
                        "context_processors": [
                            "django.template.context_processors.request",
                        ],
                    },
                }
            ],
            PLUGINS_CONFIG={
                "netbox_wyesim": {
                    "default_compliance_profile": "NEC_80",
                    "default_fallback_watts": 300,
                    "default_power_factor": 0.95,
                    "default_ambient_temp_c": 35.0,
                    "max_pdu_cascade_depth": 8,
                    "default_thd_percent": 15.0,
                    "include_planned_default": True,
                }
            },
        )
        # Register plugin template dir
        from pathlib import Path

        settings.TEMPLATES[0]["DIRS"] = [
            str(Path(__file__).resolve().parent.parent / "netbox_wyesim" / "templates")
        ]
        django.setup()

    # netbox + netbox.plugins
    netbox_mod = types.ModuleType("netbox")
    plugins_mod = types.ModuleType("netbox.plugins")

    class PluginConfig:
        def ready(self):
            return None

    class PluginTemplateExtension:
        models: list[str] = []

        def __init__(self, context: dict[str, Any]):
            self.context = context

        def render(self, template_name: str, extra_context: dict[str, Any] | None = None):
            from django.template.loader import render_to_string

            ctx = {**self.context, **(extra_context or {})}
            return render_to_string(template_name, ctx)

    class PluginMenuItem:
        def __init__(self, link: str, link_text: str, permissions: list[str] | None = None):
            self.link = link
            self.link_text = link_text
            self.permissions = permissions or []

    class PluginMenu:
        def __init__(self, label: str, icon_class: str = "", groups: tuple = ()):
            self.label = label
            self.icon_class = icon_class
            self.groups = groups

    plugins_mod.PluginConfig = PluginConfig
    plugins_mod.PluginTemplateExtension = PluginTemplateExtension
    plugins_mod.PluginMenuItem = PluginMenuItem
    plugins_mod.PluginMenu = PluginMenu

    # netbox.views.generic.ObjectView
    views_mod = types.ModuleType("netbox.views")
    generic_mod = types.ModuleType("netbox.views.generic")
    from django.views import View

    class ObjectView(View):
        queryset = None
        template_name = ""
        tab = None

    generic_mod.ObjectView = ObjectView
    views_mod.generic = generic_mod

    # utilities.views
    utilities_mod = types.ModuleType("utilities")
    uviews_mod = types.ModuleType("utilities.views")

    class ViewTab:
        def __init__(self, label: str, weight: int = 1000, permission: str = "", visible=None):
            self.label = label
            self.weight = weight
            self.permission = permission
            self.visible = visible

    def register_model_view(model, name="", path=""):
        def decorator(cls):
            REGISTERED_MODEL_VIEWS.append((model, name, path, cls))
            return cls

        return decorator

    uviews_mod.ViewTab = ViewTab
    uviews_mod.register_model_view = register_model_view

    # dcim.models stub (for importability of views.py / api/views.py)
    dcim_mod = types.ModuleType("dcim")
    dcim_models_mod = types.ModuleType("dcim.models")

    class _FakeQS:
        def __init__(self, items=None):
            self._items = list(items or [])

        def restrict(self, user, action):
            return self

        def filter(self, **kwargs):
            out = []
            for item in self._items:
                if all(getattr(item, k, None) == v for k, v in kwargs.items()):
                    out.append(item)
            return _FakeQS(out)

        def select_related(self, *args):
            return self

        def prefetch_related(self, *args):
            return self

        def first(self):
            return self._items[0] if self._items else None

        def all(self):
            return self

        def __iter__(self):
            return iter(self._items)

    class Rack:
        objects = _FakeQS([])

    class PowerPanel:
        objects = _FakeQS([])

    class Site:
        objects = _FakeQS([])

    dcim_models_mod.Rack = Rack
    dcim_models_mod.PowerPanel = PowerPanel
    dcim_models_mod.Site = Site

    sys.modules.setdefault("netbox", netbox_mod)
    sys.modules.setdefault("netbox.plugins", plugins_mod)
    sys.modules.setdefault("netbox.views", views_mod)
    sys.modules.setdefault("netbox.views.generic", generic_mod)
    sys.modules.setdefault("utilities", utilities_mod)
    sys.modules.setdefault("utilities.views", uviews_mod)
    sys.modules.setdefault("dcim", dcim_mod)
    sys.modules.setdefault("dcim.models", dcim_models_mod)


_install_netbox_stubs()


# ---------------------------------------------------------------------------
# Rich in-memory FakeNetBoxOrmAdapter supporting RBAC .restrict() semantics
# ---------------------------------------------------------------------------


@dataclass
class FakeMeta:
    model_name: str


@dataclass
class FakeSite:
    pk: int
    name: str
    slug: str = "site-1"


@dataclass
class FakeManufacturer:
    name: str


@dataclass
class FakeDeviceType:
    slug: str
    model: str
    manufacturer: FakeManufacturer
    u_height: int = 2


@dataclass
class FakeRole:
    slug: str
    name: str


@dataclass
class FakePowerPanel:
    pk: int
    name: str
    custom_field_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakePowerFeed:
    pk: int
    name: str
    power_panel: FakePowerPanel | None = None
    rack: Any = None
    status: str = "active"
    supply: str = "ac"
    phase: str = "three-phase"
    voltage: int = 415
    amperage: int = 60
    max_utilization: int = 80
    custom_field_data: dict[str, Any] = field(default_factory=dict)
    _meta: FakeMeta = field(default_factory=lambda: FakeMeta("powerfeed"))


@dataclass
class FakeRack:
    pk: int
    name: str
    site: FakeSite | None = None
    status: str = "active"


@dataclass
class FakeDevice:
    pk: int
    name: str
    rack: FakeRack | None = None
    device_type: FakeDeviceType | None = None
    role: FakeRole | None = None
    position: int | None = 1
    status: str = "active"
    custom_field_data: dict[str, Any] = field(default_factory=dict)
    config_context: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakePowerPort:
    pk: int
    name: str
    device: FakeDevice
    type: str = "iec-60320-c20"
    allocated_draw: int | None = None
    maximum_draw: int | None = None
    connected_endpoints: list[Any] = field(default_factory=list)


@dataclass
class FakePowerOutlet:
    pk: int
    name: str
    device: FakeDevice
    type: str = "iec-60320-c19"
    power_port: FakePowerPort | None = None
    feed_leg: str | None = None
    connected_endpoints: list[Any] = field(default_factory=list)
    _meta: FakeMeta = field(default_factory=lambda: FakeMeta("poweroutlet"))


@dataclass
class FakeModuleType:
    custom_field_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeModule:
    pk: int
    device: FakeDevice
    module_type: FakeModuleType | None = None
    custom_field_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeUser:
    username: str = "admin"
    hidden_device_pks: set[int] = field(default_factory=set)
    hidden_feed_pks: set[int] = field(default_factory=set)
    is_authenticated: bool = True

    def has_perm(self, perm: str) -> bool:
        return perm == "dcim.view_rack"


class FakeNetBoxOrmAdapter:
    """In-memory adapter mirroring NetBox `.restrict(user, 'view')` behavior."""

    def __init__(
        self,
        *,
        devices: list[FakeDevice] | None = None,
        feeds: list[FakePowerFeed] | None = None,
        ports: list[FakePowerPort] | None = None,
        outlets: list[FakePowerOutlet] | None = None,
        modules: list[FakeModule] | None = None,
    ):
        self.devices = devices or []
        self.feeds = feeds or []
        self.ports = ports or []
        self.outlets = outlets or []
        self.modules = modules or []

    def get_netbox_version(self) -> str:
        return "4.6.0"

    def _visible_dev(self, dev: FakeDevice, user: FakeUser) -> bool:
        return dev.pk not in user.hidden_device_pks

    def _visible_feed(self, feed: FakePowerFeed, user: FakeUser) -> bool:
        return feed.pk not in user.hidden_feed_pks

    def get_rack_devices(self, rack: FakeRack, user: FakeUser) -> list[FakeDevice]:
        return [d for d in self.devices if d.rack is rack and self._visible_dev(d, user)]

    def get_rack_power_feeds(self, rack: FakeRack, user: FakeUser) -> list[FakePowerFeed]:
        return [f for f in self.feeds if f.rack is rack and self._visible_feed(f, user)]

    def get_power_panel_racks(self, power_panel: FakePowerPanel, user: FakeUser) -> list[FakeRack]:
        racks: list[FakeRack] = []
        seen: set[int] = set()
        for f in self.feeds:
            if f.power_panel is power_panel and f.rack is not None and self._visible_feed(f, user):
                if f.rack.pk not in seen:
                    seen.add(f.rack.pk)
                    racks.append(f.rack)
        return racks

    def get_site_racks(self, site: FakeSite, user: FakeUser) -> list[FakeRack]:
        seen: set[int] = set()
        racks: list[FakeRack] = []
        for d in self.devices:
            if d.rack is not None and d.rack.site is site and d.rack.pk not in seen:
                seen.add(d.rack.pk)
                racks.append(d.rack)
        for f in self.feeds:
            if (
                f.rack is not None
                and f.rack.site is site
                and self._visible_feed(f, user)
                and f.rack.pk not in seen
            ):
                seen.add(f.rack.pk)
                racks.append(f.rack)
        return racks

    def get_power_ports_for_device(self, device: FakeDevice, user: FakeUser) -> list[FakePowerPort]:
        if not self._visible_dev(device, user):
            return []
        return [p for p in self.ports if p.device is device]

    def get_power_outlets_for_device(
        self, device: FakeDevice, user: FakeUser
    ) -> list[FakePowerOutlet]:
        if not self._visible_dev(device, user):
            return []
        return [o for o in self.outlets if o.device is device]

    def get_modules_for_device(self, device: FakeDevice, user: FakeUser) -> list[FakeModule]:
        if not self._visible_dev(device, user):
            return []
        return [m for m in self.modules if m.device is device]

    def get_connected_endpoints(self, component: Any, user: FakeUser) -> tuple[list[Any], bool]:
        visible: list[Any] = []
        redacted = False
        for ep in getattr(component, "connected_endpoints", []):
            if isinstance(ep, FakePowerFeed):
                if self._visible_feed(ep, user):
                    visible.append(ep)
                else:
                    redacted = True
            elif isinstance(ep, FakePowerOutlet):
                if self._visible_dev(ep.device, user):
                    visible.append(ep)
                else:
                    redacted = True
            else:
                visible.append(ep)
        return visible, redacted

    def is_pdu_device(self, device: FakeDevice, outlets: list[Any]) -> bool:
        if outlets:
            return True
        return device.role is not None and "pdu" in device.role.slug.lower()

    def get_device_config_context(self, device: FakeDevice) -> dict[str, Any]:
        return device.config_context
