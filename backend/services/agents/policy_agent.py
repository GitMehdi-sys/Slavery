from zoneinfo import ZoneInfo


class PlacePolicyAgent:
    """Find and evaluate the configured place policy without making a conduct decision."""

    name = 'place_policy'

    def run(self, node_id, stream_id, action_key, timestamp):
        from apps.policies.models import ConductPolicy, PlaceZone

        zone = PlaceZone.objects.select_related('place').filter(
            node_id=node_id, stream_id=stream_id, is_active=True, place__is_active=True,
        ).first()
        result = {'zone': zone, 'policy': None, 'evaluation': {'applicable': False, 'reason': 'camera_not_mapped'}}
        if not zone:
            return result
        policy = ConductPolicy.objects.filter(place=zone.place, zone=zone, action_key=action_key, is_active=True).first()
        if policy is None:
            policy = ConductPolicy.objects.filter(place=zone.place, zone__isnull=True, action_key=action_key, is_active=True).first()
        if policy is None:
            result.update({'evaluation': {'applicable': False, 'reason': 'no_active_action_policy'}})
            return result

        local_event = timestamp.astimezone(ZoneInfo(zone.place.timezone))
        date = local_event.date()
        if policy.effective_from and date < policy.effective_from:
            reason = 'policy_not_yet_effective'
        elif policy.effective_until and date > policy.effective_until:
            reason = 'policy_expired'
        elif not policy.schedule_id:
            reason = 'active_policy_without_schedule'
        else:
            schedule = policy.schedule
            grace = max(policy.grace_period_minutes, schedule.grace_period_minutes)
            minute = local_event.hour * 60 + local_event.minute
            start = schedule.starts_at.hour * 60 + schedule.starts_at.minute - grace
            end = schedule.ends_at.hour * 60 + schedule.ends_at.minute + grace
            dates_ok = (not schedule.effective_from or date >= schedule.effective_from) and (not schedule.effective_until or date <= schedule.effective_until)
            if not schedule.is_active:
                reason = 'schedule_inactive'
            elif local_event.weekday() not in schedule.weekdays or not dates_ok:
                reason = 'outside_schedule_dates'
            elif not start <= minute <= end:
                reason = 'outside_schedule_hours'
            else:
                reason = 'active_schedule'

        applicable = reason in ('active_policy_without_schedule', 'active_schedule')
        result.update({
            'policy': policy,
            'evaluation': {
                'applicable': applicable,
                'reason': reason,
                'place_id': zone.place_id,
                'zone_id': zone.id,
                'policy_id': policy.id,
                'action_key': action_key,
                'point_delta': policy.point_delta,
                'cooldown_seconds': policy.cooldown_seconds,
                'daily_cap': policy.daily_cap,
                'requires_human_review': True,
                'evaluated_at': local_event.isoformat(),
            },
        })
        return result
