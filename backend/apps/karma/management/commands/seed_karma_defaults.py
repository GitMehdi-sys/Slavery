from django.core.management.base import BaseCommand
from apps.karma.models import ScoringRule
from apps.gamification.models import Achievement


DEFAULT_RULES = [
    {
        'action_key': 'helping',
        'label': 'Helping Someone',
        'point_delta': 10,
        'description_template': 'Helped a fellow citizen on camera ({delta} karma)',
        'cooldown_seconds': 60,
        'daily_cap': 10,
    },
    {
        'action_key': 'cleaning',
        'label': 'Cleaning Public Space',
        'point_delta': 8,
        'description_template': 'Kept the environment clean ({delta} karma)',
        'cooldown_seconds': 60,
        'daily_cap': 8,
    },
    {
        'action_key': 'holding_door',
        'label': 'Holding Door Open',
        'point_delta': 5,
        'description_template': 'Held the door for others ({delta} karma)',
        'cooldown_seconds': 30,
        'daily_cap': 10,
    },
    {
        'action_key': 'littering',
        'label': 'Littering',
        'point_delta': -5,
        'description_template': 'Littered in a monitored zone ({delta} karma)',
        'cooldown_seconds': 45,
        'daily_cap': 10,
    },
    {
        'action_key': 'fighting',
        'label': 'Physical Altercation / Fighting',
        'point_delta': -25,
        'description_template': 'Detected fighting behavior ({delta} karma)',
        'cooldown_seconds': 120,
        'daily_cap': 5,
    },
    {
        'action_key': 'running',
        'label': 'Running in Restricted Corridor',
        'point_delta': -2,
        'description_template': 'Running detected in calm zone ({delta} karma)',
        'cooldown_seconds': 30,
        'daily_cap': 5,
    },
]

DEFAULT_ACHIEVEMENTS = [
    {
        'code': 'GOOD_CITIZEN_5',
        'title': 'Good Citizen',
        'description': 'Perform 5 positive acts within 7 days.',
        'badge_icon_url': 'https://api.dicebear.com/9.x/shapes/svg?seed=GoodCitizen',
        'criteria_json': {'positive_acts_last_7_days': 5},
    },
    {
        'code': 'GUARDIAN_100',
        'title': 'Civic Guardian',
        'description': 'Reach 100 total karma points.',
        'badge_icon_url': 'https://api.dicebear.com/9.x/shapes/svg?seed=Guardian100',
        'criteria_json': {'total_karma_gte': 100},
    },
    {
        'code': 'PARAGON_FIRST',
        'title': 'Paragon Legend',
        'description': 'Ascend to 500 total karma points.',
        'badge_icon_url': 'https://api.dicebear.com/9.x/shapes/svg?seed=Paragon500',
        'criteria_json': {'total_karma_gte': 500},
    },
    {
        'code': 'STREAK_7',
        'title': '7-Day Integrity Streak',
        'description': 'Stay active for 7 consecutive days.',
        'badge_icon_url': 'https://api.dicebear.com/9.x/shapes/svg?seed=Streak7',
        'criteria_json': {'streak_days_gte': 7},
    },
    {
        'code': 'DOOR_KEEPER_10',
        'title': 'Courtesy Keeper',
        'description': 'Hold the door open 10 times.',
        'badge_icon_url': 'https://api.dicebear.com/9.x/shapes/svg?seed=DoorKeeper',
        'criteria_json': {'action_key_count': {'key': 'holding_door', 'count': 10}},
    },
]


class Command(BaseCommand):
    help = 'Seed default scoring rules and gamification achievements'

    def handle(self, *args, **options):
        for r in DEFAULT_RULES:
            ScoringRule.objects.update_or_create(
                action_key=r['action_key'],
                defaults=r,
            )
        for a in DEFAULT_ACHIEVEMENTS:
            Achievement.objects.update_or_create(
                code=a['code'],
                defaults=a,
            )
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(DEFAULT_RULES)} scoring rules and {len(DEFAULT_ACHIEVEMENTS)} achievements."
        ))
