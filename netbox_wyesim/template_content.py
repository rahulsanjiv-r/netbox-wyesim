from netbox.plugins import PluginTemplateExtension


class RackPowerFailoverCard(PluginTemplateExtension):
    """Lightweight summary card injected onto Rack and PowerPanel detail pages."""

    models = ["dcim.rack", "dcim.powerpanel"]

    def right_page(self):
        obj = self.context.get("object")
        is_rack = getattr(getattr(obj, "_meta", None), "model_name", "") == "rack"
        return self.render(
            "netbox_wyesim/inc/rack_power_card.html",
            extra_context={"is_rack": is_rack},
        )


template_extensions = [RackPowerFailoverCard]
