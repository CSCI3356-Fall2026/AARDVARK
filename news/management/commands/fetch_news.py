from django.core.management.base import BaseCommand

from news.feeds import refresh
from news.sources import SOURCES


class Command(BaseCommand):
    help = "Pull the latest stories from every credited news source (news/sources.py)."

    def add_arguments(self, parser):
        parser.add_argument("--source", choices=[s["key"] for s in SOURCES], help="Only fetch this one source.")

    def handle(self, *args, **options):
        sources = [s for s in SOURCES if not options["source"] or s["key"] == options["source"]]
        for key, result in refresh(sources).items():
            style = self.style.ERROR if isinstance(result, str) else self.style.SUCCESS
            self.stdout.write(style(f"{key}: {result if isinstance(result, str) else f'{result} new'}"))
