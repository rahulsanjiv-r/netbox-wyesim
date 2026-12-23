from django.urls import path

from .views import PowerPanelTopologyAPIView, RackTopologyAPIView, SiteTopologyAPIView

# Required for reverse('plugins-api:netbox_wyesim-api:rack-topology', ...)
app_name = "netbox_wyesim-api"

urlpatterns = [
    path(
        "racks/<int:pk>/topology/",
        RackTopologyAPIView.as_view(),
        name="rack-topology",
    ),
    path(
        "power-panels/<int:pk>/topology/",
        PowerPanelTopologyAPIView.as_view(),
        name="powerpanel-topology",
    ),
    path(
        "sites/<int:pk>/topology/",
        SiteTopologyAPIView.as_view(),
        name="site-topology",
    ),
]
