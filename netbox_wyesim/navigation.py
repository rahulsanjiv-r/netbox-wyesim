from netbox.plugins import PluginMenu, PluginMenuItem

menu = PluginMenu(
    label="Wyesim Power",
    icon_class="mdi mdi-flash-outline",
    groups=(
        (
            "Pre-Change Validation",
            (
                PluginMenuItem(
                    link="plugins:netbox_wyesim:overview",
                    link_text="Rack Power Failover",
                    permissions=["dcim.view_rack"],
                ),
            ),
        ),
    ),
)
