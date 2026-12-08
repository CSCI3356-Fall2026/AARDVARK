from django.db.models import Q
from .models import Connection


def accepted_connections(user):
    return Connection.objects.filter(Q(from_user=user)|Q(to_user=user), status=Connection.Accepted)


def connected(user, other):
    return user.is_authenticated and user.pk != other.pk and accepted_connections(user).filter(Q(from_user=other)|Q(to_user=other)).exists()


def connected_ids(user):
    ids=set()
    for first,second in accepted_connections(user).values_list("from_user_id","to_user_id"):
        ids.add(second if first==user.pk else first)
    return ids
