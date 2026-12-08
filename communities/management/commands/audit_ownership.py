from django.core.management.base import BaseCommand
from clubs.models import Club, ClubMembership
from communities.models import Community, CommunityMembership


class Command(BaseCommand):
    help = 'Audit ownership; --repair only restores memberships for already recorded owners. Never guesses an owner.'

    def add_arguments(self, parser):
        parser.add_argument('--repair', action='store_true')

    def handle(self, *args, **options):
        for model, membership, relation in [(Club, ClubMembership, 'club'), (Community, CommunityMembership, 'community')]:
            missing = 0
            for group in model.objects.exclude(manager_id=None).iterator():
                fields = {relation: group, 'user_id': group.manager_id}
                if not membership.objects.filter(**fields).exists():
                    missing += 1
                    if options['repair']:
                        membership.objects.get_or_create(**fields)
            self.stdout.write(f'{model.__name__}: {missing} missing owner memberships; '
                              f'{model.objects.filter(manager_id=None).count()} unassigned owners (manual review required).')
