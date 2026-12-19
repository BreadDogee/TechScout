from datetime import date
from uuid import NAMESPACE_URL, uuid5
from techscout.domain.filters import PhoneSpecs
from techscout.domain.models import Candidate


def demo_specs(index: int) -> PhoneSpecs:
    ios = index % 5 == 0
    wireless = index % 3 != 1
    return PhoneSpecs(
        telephoto=index % 6, ultrawide=(index + 2) % 6, main_camera=3 + index % 3,
        front_camera=2 + index % 4, endurance=2 + (index + 1) % 4,
        durability=2 + (index + 2) % 4, speed=2 + (index + 3) % 4,
        ram_management=2 + index % 4, os_responsiveness=3 + (index + 1) % 3,
        thermal_stability=2 + (index + 1) % 4, speakers=2 + (index + 2) % 4,
        screen_inches=(6.15, 6.42, 6.73, 6.82)[index % 4],
        pwm_modulation_pct=(5, 12, 8, 24)[index % 4],
        infrared=not ios and index % 3 == 0, lidar=ios and index % 2 == 0,
        wired_watts=(25, 45, 65, 90)[index % 4],
        wireless_charging=wireless, wireless_watts=(15 + index % 4 * 5) if wireless else 0,
        reverse_charging=wireless and index % 2 == 0, esim=index % 3 != 0,
        fingerprint=not ios, os="ios" if ios else "android",
        segment=("ultra_flagship", "flagship", "sub_flagship", "budget")[index % 4],
    )


def demo_candidates() -> list[Candidate]:
    # Synthetic test fixtures, not real manufacturers, specifications or verified prices.
    return [Candidate(model_id=str(uuid5(NAMESPACE_URL, f"techscout-demo-model-{i}")),
                      offer_id=str(uuid5(NAMESPACE_URL, f"techscout-demo-offer-{i}")),
                      name=f"Учебный смартфон {i:02}", sku=f"DEMO-{i:02}",
                      storage_gb=[64, 128, 256, 512][i % 4], region="global",
                      nfc_payment=None if i % 7 == 0 else i % 4 != 0,
                      updates_until=date(2030 + i % 3, 12, 31) if i % 6 else None,
                      price_rub=10000 + i * 1500, delivery_rub=500, is_demo=True,
                      camera=None, battery=None, performance=None, specs=demo_specs(i))
            for i in range(1, 25)]
