from django.urls import path

from .views import RackTopologyAPIView

# Required for reverse('plugins-api:netbox_wyesim-api:rack-topology', ...)
app_name = "netbox_wyesim-api"

urlpatterns = [
    path(
        "racks/<int:pk>/topology/",
        RackTopologyAPIView.as_view(),
        name="rack-topology",
    ),
]
