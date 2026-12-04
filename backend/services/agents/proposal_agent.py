from datetime import datetime, timezone


class EventProposalAgent:
    """Normalize an edge proposal; it does not infer conduct or intent."""

    name = 'event_proposal'

    def run(self, event_data):
        start = event_data.get('event_start')
        end = event_data.get('event_end')
        if start and end and end < start:
            raise ValueError('Event end time precedes its start time.')
        raw_timestamp = event_data.get('timestamp')
        if isinstance(raw_timestamp, (int, float)) and raw_timestamp > 0:
            timestamp = datetime.fromtimestamp(raw_timestamp, tz=timezone.utc)
        elif isinstance(raw_timestamp, datetime):
            timestamp = raw_timestamp
        else:
            timestamp = end or start or datetime.now(timezone.utc)
        complete = bool(start and end and event_data.get('track_id', -1) >= 0)
        return {
            'timestamp': timestamp,
            'event_start': start,
            'event_end': end,
            'object_tracks': event_data.get('object_tracks') or [],
            'temporal_model': event_data.get('temporal_model', ''),
            'proposal_complete': complete,
            'proposal_status': 'temporal_event' if complete else 'legacy_or_incomplete',
        }
