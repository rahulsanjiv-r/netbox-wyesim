from django.urls import path

# Explicitly import views so @register_model_view decorators always execute at URL load time.
from . import views

urlpatterns = [
    path("", views.WyesimOverviewView.as_view(), name="overview"),
]
