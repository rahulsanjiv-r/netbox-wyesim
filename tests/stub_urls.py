from django.urls import include, path

from netbox_wyesim import urls as plugin_urls
from netbox_wyesim.api import urls as api_urls
from netbox_wyesim.views import RackWyesimTabView

_plugins_patterns = [
    path("wyesim/", include((plugin_urls.urlpatterns, "netbox_wyesim"))),
]
_plugins_api_patterns = [
    path("wyesim/", include((api_urls.urlpatterns, "netbox_wyesim-api"))),
]

urlpatterns = [
    path("plugins/", include((_plugins_patterns, "plugins"))),
    path("api/plugins/", include((_plugins_api_patterns, "plugins-api"))),
    path(
        "dcim/racks/<int:pk>/power-failover/", RackWyesimTabView.as_view(), name="dcim:rack_wyesim"
    ),
]
