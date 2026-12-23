from netbox.plugins import PluginTemplateExtension


class RackPowerFailoverCard(PluginTemplateExtension):
    """Lightweight summary card injected onto Rack, PowerPanel, and Site detail pages."""

    models = ["dcim.rack", "dcim.powerpanel", "dcim.site"]

    def right_page(self):
        obj = self.context.get("object")
        model_name = getattr(getattr(obj, "_meta", None), "model_name", "")
        return self.render(
            "netbox_wyesim/inc/rack_power_card.html",
            extra_context={"target_model": model_name},
        )


template_extensions = [RackPowerFailoverCard]
