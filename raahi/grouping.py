"""Compatible visit grouping at verified entrances and split-on-infeasibility helpers."""

from __future__ import annotations

from collections import defaultdict

from raahi.models import (
    Order,
    RejectedMergeRecord,
    ScenarioSettings,
    VisitGroup,
    seconds_to_ist,
)


def make_singleton_visits(orders: list[Order], settings: ScenarioSettings) -> list[VisitGroup]:
    """Create one VisitGroup per parcel (used by Plans A and B)."""
    service_s = (settings.entry_service_min + settings.per_parcel_service_min) * 60
    visits: list[VisitGroup] = []
    for o in sorted(orders, key=lambda x: (x.effective_end_s, x.order_id)):
        visits.append(
            VisitGroup(
                visit_id=f"V_{o.order_id}",
                entrance_id=o.entrance_id,
                lat=o.lat,
                lon=o.lon,
                order_ids=(o.order_id,),
                total_weight_g=o.weight_g,
                service_duration_s=service_s,
                earliest_start_s=o.effective_start_s,
                latest_start_s=o.effective_end_s - service_s,
                effective_window_end_s=o.effective_end_s,
                entry_time_saved_s=0,
            )
        )
    return visits


def _service_seconds(num_parcels: int, settings: ScenarioSettings) -> int:
    return (settings.entry_service_min + settings.per_parcel_service_min * num_parcels) * 60


def build_compatible_visits(
    orders: list[Order],
    settings: ScenarioSettings,
) -> tuple[list[VisitGroup], list[RejectedMergeRecord]]:
    """Group parcels sharing a verified entrance_id into compatible visits.

    Rules from spec:
    - Same verified entrance_id and compatible coordinates (within 1e-6 deg).
    - Sort by closing time (effective_end_s), then order_id.
    - Check full group feasibility after each candidate merge:
      load <= rider_capacity_g,
      service = 3 min entry + 2 min * len(G),
      earliest_start = max(effective starts),
      latest_start = min(effective ends) - service,
      earliest_start <= latest_start, and feasible within shift bounds.
    """
    by_entrance: dict[str, list[Order]] = defaultdict(list)
    for o in orders:
        by_entrance[o.entrance_id].append(o)

    visits: list[VisitGroup] = []
    rejections: list[RejectedMergeRecord] = []

    for entrance_id in sorted(by_entrance.keys()):
        ent_orders = sorted(
            by_entrance[entrance_id],
            key=lambda o: (o.effective_end_s, o.order_id),
        )
        groups: list[list[Order]] = []

        for parcel in ent_orders:
            merged = False
            for g_idx, group in enumerate(groups):
                cand_vid = f"V_{entrance_id}_{g_idx + 1}"
                anchor = group[0]
                if abs(parcel.lat - anchor.lat) > 1e-6 or abs(parcel.lon - anchor.lon) > 1e-6:
                    rejections.append(
                        RejectedMergeRecord(
                            order_id=parcel.order_id,
                            entrance_id=entrance_id,
                            candidate_visit_id=cand_vid,
                            reason_code="coord_mismatch",
                            detail="Coordinates do not match anchor parcel for this entrance.",
                        )
                    )
                    continue

                candidate = group + [parcel]
                total_w = sum(o.weight_g for o in candidate)
                if total_w > settings.rider_capacity_g:
                    rejections.append(
                        RejectedMergeRecord(
                            order_id=parcel.order_id,
                            entrance_id=entrance_id,
                            candidate_visit_id=cand_vid,
                            reason_code="capacity_exceeded",
                            detail=(
                                f"Combined weight {total_w} g exceeds rider limit "
                                f"{settings.rider_capacity_g} g."
                            ),
                        )
                    )
                    continue

                svc_s = _service_seconds(len(candidate), settings)
                earliest = max(o.effective_start_s for o in candidate)
                eff_end = min(o.effective_end_s for o in candidate)
                latest = eff_end - svc_s

                eff_earliest = max(earliest, settings.shift_start_s)
                eff_latest = min(latest, settings.shift_end_s - svc_s)

                if eff_earliest > eff_latest:
                    # Distinguish confirmed slot restriction from promised window mismatch
                    raw_earliest = max(o.window_start_s for o in candidate)
                    raw_latest = min(o.window_end_s for o in candidate) - svc_s
                    has_conf = any(o.has_confirmation for o in candidate)
                    if has_conf and raw_earliest <= raw_latest:
                        reason_code = "confirmed_slot_conflict"
                        detail = (
                            f"Confirmed slot tightens window so {parcel.order_id} cannot share "
                            f"{cand_vid} (needs {svc_s // 60} min service)."
                        )
                    else:
                        reason_code = "window_conflict"
                        detail = (
                            f"Shared start infeasible for {parcel.order_id} with {cand_vid}: "
                            f"earliest {seconds_to_ist(eff_earliest)} > latest {seconds_to_ist(eff_latest)} "
                            f"for {svc_s // 60} min service."
                        )
                    rejections.append(
                        RejectedMergeRecord(
                            order_id=parcel.order_id,
                            entrance_id=entrance_id,
                            candidate_visit_id=cand_vid,
                            reason_code=reason_code,
                            detail=detail,
                        )
                    )
                    continue

                group.append(parcel)
                merged = True
                break

            if not merged:
                groups.append([parcel])

        for g_idx, group in enumerate(groups):
            svc_s = _service_seconds(len(group), settings)
            earliest = max(o.effective_start_s for o in group)
            eff_end = min(o.effective_end_s for o in group)
            latest = eff_end - svc_s
            entry_saved_s = max(0, (len(group) - 1) * settings.entry_service_min * 60)
            vid = f"V_{entrance_id}" if len(groups) == 1 else f"V_{entrance_id}_{g_idx + 1}"
            visits.append(
                VisitGroup(
                    visit_id=vid,
                    entrance_id=entrance_id,
                    lat=group[0].lat,
                    lon=group[0].lon,
                    order_ids=tuple(o.order_id for o in group),
                    total_weight_g=sum(o.weight_g for o in group),
                    service_duration_s=svc_s,
                    earliest_start_s=earliest,
                    latest_start_s=latest,
                    effective_window_end_s=eff_end,
                    entry_time_saved_s=entry_saved_s,
                )
            )

    visits.sort(key=lambda v: (v.effective_window_end_s, v.visit_id))
    return visits, rejections


def split_visit_group(
    visit: VisitGroup,
    order_lookup: dict[str, Order],
    settings: ScenarioSettings,
) -> list[VisitGroup]:
    """Split an unroutable multi-parcel VisitGroup into singleton visits for retry."""
    if len(visit.order_ids) <= 1:
        return [visit]
    sub_orders = [order_lookup[oid] for oid in visit.order_ids]
    return make_singleton_visits(sub_orders, settings)

