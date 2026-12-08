from django import template

from .. import services

register = template.Library()


@register.simple_tag
def player_flair(user):
    """{% player_flair some_user as flair %} gives frame_class, banner_class, badges and points."""
    return services.flair_for(user)
