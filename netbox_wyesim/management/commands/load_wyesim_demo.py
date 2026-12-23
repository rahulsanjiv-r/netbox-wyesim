"""Idempotent 1-command 42U dual-PDU 3-phase demo fixture seeder for netbox-wyesim."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = (
        "Load a 42U dual-PDU 3-phase demo rack with an intentional phase imbalance, "
        "N-1 failover trip, 0U vertical PDUs, planned server, SPOF switch, and uncabled node."
    )

    @transaction.atomic
    def handle(self, *args, **options):
        from dcim.models import (
            Cable,
            Device,
            DeviceRole,
            DeviceType,
            Manufacturer,
            PowerFeed,
            PowerOutlet,
            PowerPanel,
            PowerPort,
            Rack,
            Site,
        )

        site, _ = Site.objects.get_or_create(
            slug="wyesim-demo-dc",
            defaults={"name": "Wyesim Demo DC", "status": "active"},
        )
        rack, _ = Rack.objects.get_or_create(
            site=site,
            name="WYESIM-DEMO-R14",
            defaults={"u_height": 42, "status": "active"},
        )

        panel_a, _ = PowerPanel.objects.get_or_create(site=site, name="Panel-A")
        panel_b, _ = PowerPanel.objects.get_or_create(site=site, name="Panel-B")

        feed_a, _ = PowerFeed.objects.get_or_create(
            power_panel=panel_a,
            name="Feed-A",
            defaults={
                "rack": rack,
                "status": "active",
                "supply": "ac",
                "phase": "three-phase",
                "voltage": 415,
                "amperage": 60,
                "max_utilization": 80,
            },
        )
        feed_b, _ = PowerFeed.objects.get_or_create(
            power_panel=panel_b,
            name="Feed-B",
            defaults={
                "rack": rack,
                "status": "active",
                "supply": "ac",
                "phase": "three-phase",
                "voltage": 415,
                "amperage": 60,
                "max_utilization": 80,
            },
        )

        pdu_mfr, _ = Manufacturer.objects.get_or_create(slug="apc", defaults={"name": "APC"})
        srv_mfr, _ = Manufacturer.objects.get_or_create(slug="dell", defaults={"name": "Dell"})
        pdu_role, _ = DeviceRole.objects.get_or_create(
            slug="pdu", defaults={"name": "PDU", "color": "607d8b"}
        )
        srv_role, _ = DeviceRole.objects.get_or_create(
            slug="server", defaults={"name": "Server", "color": "2196f3"}
        )
        net_role, _ = DeviceRole.objects.get_or_create(
            slug="switch", defaults={"name": "Switch", "color": "4caf50"}
        )

        pdu_type, _ = DeviceType.objects.get_or_create(
            manufacturer=pdu_mfr,
            slug="apc-apdu11450me",
            defaults={"model": "APC APDU11450ME", "u_height": 0},
        )
        srv_type, _ = DeviceType.objects.get_or_create(
            manufacturer=srv_mfr,
            slug="poweredge-r760xa",
            defaults={"model": "PowerEdge R760xa", "u_height": 2},
        )
        sw_type, _ = DeviceType.objects.get_or_create(
            manufacturer=srv_mfr,
            slug="tor-switch-1u",
            defaults={"model": "ToR Switch 1U", "u_height": 1},
        )

        def ensure_pdu(name: str, feed: PowerFeed) -> tuple[Device, list[PowerOutlet]]:
            pdu, _ = Device.objects.get_or_create(
                site=site,
                name=name,
                defaults={
                    "rack": rack,
                    "device_type": pdu_type,
                    "role": pdu_role,
                    "position": None,  # 0U vertical PDU
                    "status": "active",
                },
            )
            inlet, _ = PowerPort.objects.get_or_create(
                device=pdu, name="Inlet-1", defaults={"type": "iec-60309-3p-n-e-6h"}
            )
            if inlet.cable_id is None and feed.cable_id is None:
                Cable(a_terminations=[feed], b_terminations=[inlet]).save()
            legs = ["A", "B", "C"]
            outlets: list[PowerOutlet] = []
            # Seed 21 outlets covering B1 (1..7), B2 (8..14), B3 (15..21) matching APC APDU11450ME:
            # 3x C13/C15 + 4x hybrid C13/C15/C19/C21 per branch.
            for idx in range(1, 22):
                pos_in_branch = (idx - 1) % 7
                branch_idx = (idx - 1) // 7
                out, _ = PowerOutlet.objects.get_or_create(
                    device=pdu,
                    name=f"Outlet {idx}",
                    defaults={
                        "type": "iec-60320-c19" if pos_in_branch >= 3 else "iec-60320-c13",
                        "power_port": inlet,
                        "feed_leg": legs[branch_idx % 3],
                    },
                )
                outlets.append(out)
            return pdu, outlets

        _, outlets_a = ensure_pdu("PDU-R14-A", feed_a)
        _, outlets_b = ensure_pdu("PDU-R14-B", feed_b)

        def cable_if_free(outlet: PowerOutlet, port: PowerPort) -> None:
            if outlet.cable_id is None and port.cable_id is None:
                Cable(a_terminations=[outlet], b_terminations=[port]).save()

        # Intentionally pack 3 active 1000W/PSU servers onto B1 C19 outlets (4, 5, 6):
        # steady-state ~13.2A (PASS <=16A NEC), N-1 LOSS_FEED_A ~26.3A (FAIL trips B1).
        # Auto-Balance redistributes across B1/B2/B3 C19 outlets -> 0 trips.
        demo_servers = [
            ("gpu-node-01", 10, "active", 1000, 3, 3),
            ("gpu-node-02", 14, "active", 1000, 4, 4),
            ("gpu-node-03", 18, "active", 1000, 5, 5),
            ("gpu-node-planned-04", 22, "planned", 1000, 10, 10),
        ]
        for name, pos, status, watts, idx_a, idx_b in demo_servers:
            dev, _ = Device.objects.get_or_create(
                site=site,
                name=name,
                defaults={
                    "rack": rack,
                    "device_type": srv_type,
                    "role": srv_role,
                    "position": pos,
                    "face": "front",
                    "status": status,
                },
            )
            ps1, _ = PowerPort.objects.get_or_create(
                device=dev,
                name="PSU-A1",
                defaults={"type": "iec-60320-c20", "allocated_draw": watts},
            )
            ps2, _ = PowerPort.objects.get_or_create(
                device=dev,
                name="PSU-B1",
                defaults={"type": "iec-60320-c20", "allocated_draw": watts},
            )
            cable_if_free(outlets_a[idx_a], ps1)
            cable_if_free(outlets_b[idx_b], ps2)

        # Single-corded SPOF switch
        sw, _ = Device.objects.get_or_create(
            site=site,
            name="tor-sw-spof-01",
            defaults={
                "rack": rack,
                "device_type": sw_type,
                "role": net_role,
                "position": 40,
                "face": "front",
                "status": "active",
            },
        )
        sw_ps, _ = PowerPort.objects.get_or_create(
            device=sw, name="PS1", defaults={"type": "iec-60320-c14", "allocated_draw": 450}
        )
        cable_if_free(outlets_a[14], sw_ps)

        # Uncabled racked server (surfaces in unmodeled_nodes[])
        Device.objects.get_or_create(
            site=site,
            name="uncabled-srv-01",
            defaults={
                "rack": rack,
                "device_type": srv_type,
                "role": srv_role,
                "position": 30,
                "face": "front",
                "status": "active",
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded wyesim demo rack '{rack.name}' (pk={rack.pk}) in site '{site.name}'."
            )
        )
