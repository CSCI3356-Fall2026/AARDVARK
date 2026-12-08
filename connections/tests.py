from accounts.test_utils import complete_student
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import InterestTag, Major, Profile

from .models import Connection, DismissedSuggestion

User = get_user_model()


def make_student(username, first, last, majors, year=2027, interests=()):
    """A student with a complete profile (the site sends anyone without one to Edit Profile)."""
    user = User.objects.create_user(username, f"{username}@bc.edu", first_name=first, last_name=last)
    profile = Profile.objects.create(user=user, class_year=year)
    profile.majors.set([Major.objects.get_or_create(name=name)[0] for name in majors])
    complete_student(profile.user)
    profile.interests.set([InterestTag.objects.get_or_create(name=name)[0] for name in interests])
    return user


def connect(a, b, when=None):
    return Connection.objects.create(from_user=a, to_user=b, status=Connection.Accepted,
                                     time_accepted=when or timezone.now())


class ConnectionTestCase(TestCase):
    def setUp(self):
        self.me = make_student("eagle", "Baldwin", "Eagle", ["Computer Science"])
        self.walter = make_student("walter", "Walter", "Waverly", ["Economics"], year=2028)
        self.connor = make_student("connor", "Connor", "Kim", ["Computer Science"])
        self.client.force_login(self.me)

    def page(self, **params):
        return self.client.get(reverse("connections:index"), params)

    def names_in_tab(self, user, tab, **params):
        self.client.force_login(user)
        response = self.page(tab=tab, **params)
        return [row["name"] for row in response.context["rows"]]


class RequestFlowTests(ConnectionTestCase):
    def test_sending_a_request_shows_in_sent_for_me_and_received_for_them(self):
        self.client.post(reverse("connections:send", args=[self.walter.id]))
        self.assertEqual(self.names_in_tab(self.me, "sent"), ["Walter Waverly"])
        self.assertEqual(self.names_in_tab(self.walter, "received"), ["Baldwin Eagle"])
        # Not a connection until it's accepted.
        self.assertEqual(self.names_in_tab(self.me, "connections"), [])

    def test_cannot_send_a_second_request(self):
        url = reverse("connections:send", args=[self.walter.id])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(Connection.objects.count(), 1)

    def test_cannot_request_someone_who_already_requested_you(self):
        Connection.objects.create(from_user=self.walter, to_user=self.me)
        self.client.post(reverse("connections:send", args=[self.walter.id]))
        self.assertEqual(Connection.objects.count(), 1)

    def test_cannot_request_yourself(self):
        self.client.post(reverse("connections:send", args=[self.me.id]))
        self.assertEqual(Connection.objects.count(), 0)
        with self.assertRaises(IntegrityError):  # the database rule backs this up too
            Connection.objects.create(from_user=self.me, to_user=self.me)

    def test_accepting_connects_both_students_and_clears_the_request(self):
        request = Connection.objects.create(from_user=self.walter, to_user=self.me)
        self.client.post(reverse("connections:accept", args=[request.pk]))
        request.refresh_from_db()
        self.assertEqual(request.status, Connection.Accepted)
        self.assertIsNotNone(request.time_accepted)
        self.assertEqual(self.names_in_tab(self.me, "connections"), ["Walter Waverly"])
        self.assertEqual(self.names_in_tab(self.walter, "connections"), ["Baldwin Eagle"])
        self.assertEqual(self.names_in_tab(self.me, "received"), [])
        self.assertEqual(self.names_in_tab(self.walter, "sent"), [])

    def test_only_the_receiver_can_accept(self):
        request = Connection.objects.create(from_user=self.me, to_user=self.walter)
        response = self.client.post(reverse("connections:accept", args=[request.pk]))
        self.assertEqual(response.status_code, 404)
        request.refresh_from_db()
        self.assertEqual(request.status, Connection.Pending)

    def test_declining_removes_the_request_for_both(self):
        request = Connection.objects.create(from_user=self.walter, to_user=self.me)
        self.client.post(reverse("connections:decline", args=[request.pk]))
        self.assertFalse(Connection.objects.exists())

    def test_cancelling_a_sent_request(self):
        request = Connection.objects.create(from_user=self.me, to_user=self.walter)
        self.client.post(reverse("connections:cancel", args=[request.pk]))
        self.assertFalse(Connection.objects.exists())

    def test_only_the_sender_can_cancel(self):
        request = Connection.objects.create(from_user=self.walter, to_user=self.me)
        response = self.client.post(reverse("connections:cancel", args=[request.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Connection.objects.exists())

    def test_either_student_can_remove_a_connection_and_it_disappears_for_both(self):
        connection = connect(self.walter, self.me)  # Walter originally sent it; I remove it
        self.client.post(reverse("connections:remove", args=[connection.pk]))
        self.assertEqual(self.names_in_tab(self.me, "connections"), [])
        self.assertEqual(self.names_in_tab(self.walter, "connections"), [])

    def test_strangers_cannot_remove_other_peoples_connections(self):
        connection = connect(self.walter, self.connor)
        response = self.client.post(reverse("connections:remove", args=[connection.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Connection.objects.exists())

    def test_buttons_only_accept_post(self):
        request = Connection.objects.create(from_user=self.walter, to_user=self.me)
        self.assertEqual(self.client.get(reverse("connections:accept", args=[request.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("connections:send", args=[self.connor.id])).status_code, 405)

    def test_buttons_return_to_the_same_tab(self):
        request = Connection.objects.create(from_user=self.walter, to_user=self.me)
        response = self.client.post(reverse("connections:accept", args=[request.pk]),
                                    {"next": "/connections/?tab=received"})
        self.assertRedirects(response, "/connections/?tab=received")

    def test_buttons_never_redirect_to_another_website(self):
        request = Connection.objects.create(from_user=self.walter, to_user=self.me)
        response = self.client.post(reverse("connections:accept", args=[request.pk]),
                                    {"next": "https://evil.example.com/"})
        self.assertEqual(response.url, "/connections/?tab=received")


class PageTests(ConnectionTestCase):
    def test_tabs_show_request_counts(self):
        Connection.objects.create(from_user=self.walter, to_user=self.me)
        Connection.objects.create(from_user=self.connor, to_user=self.me)
        response = self.page()
        self.assertContains(response, "Received (2)")
        self.assertContains(response, "Sent (0)")

    def test_connections_sort_alphabetically_by_default(self):
        connect(self.me, self.walter, timezone.now())
        connect(self.me, self.connor, timezone.now() - timedelta(days=5))
        self.assertEqual(self.names_in_tab(self.me, "connections"), ["Connor Kim", "Walter Waverly"])

    def test_connections_can_sort_by_most_recent(self):
        connect(self.me, self.connor, timezone.now() - timedelta(days=5))
        connect(self.me, self.walter, timezone.now())
        self.assertEqual(self.names_in_tab(self.me, "connections", sort="recent"),
                         ["Walter Waverly", "Connor Kim"])

    def test_search_matches_names_before_majors(self):
        econ_name = make_student("econ", "Economics", "Fan", ["History"])  # name contains "econ"
        connect(self.me, self.walter)  # majors in Economics
        connect(self.me, econ_name)
        self.assertEqual(self.names_in_tab(self.me, "connections", q="econ"),
                         ["Economics Fan", "Walter Waverly"])

    def test_search_finds_majors(self):
        connect(self.me, self.walter)
        connect(self.me, self.connor)
        self.assertEqual(self.names_in_tab(self.me, "connections", q="economics"), ["Walter Waverly"])

    def test_search_finds_class_year(self):
        connect(self.me, self.walter)  # class of 2028
        connect(self.me, self.connor)  # class of 2027
        self.assertEqual(self.names_in_tab(self.me, "connections", q="2028"), ["Walter Waverly"])
        self.assertEqual(self.names_in_tab(self.me, "connections", q="'27"), ["Connor Kim"])

    def test_rows_show_class_year_and_majors(self):
        connect(self.me, self.walter)
        response = self.page()
        self.assertContains(response, "Walter Waverly '28")
        self.assertContains(response, "Economics")

    def test_search_only_looks_inside_the_current_tab(self):
        connect(self.me, self.walter)
        Connection.objects.create(from_user=self.connor, to_user=self.me)
        self.assertEqual(self.names_in_tab(self.me, "connections", q="connor"), [])
        self.assertEqual(self.names_in_tab(self.me, "received", q="connor"), ["Connor Kim"])

    def test_signed_out_visitors_are_sent_to_sign_in(self):
        self.client.logout()
        self.assertEqual(self.page().status_code, 302)


class SuggestionTests(ConnectionTestCase):
    def suggested_names(self):
        return [s["name"] for s in self.page().context["suggestions"]]

    def test_mutual_connections_rank_above_shared_majors(self):
        priya = make_student("priya", "Priya", "Nair", ["History"])
        connect(self.me, self.walter)
        connect(self.walter, priya)  # Priya is a mutual connection through Walter
        # Connor shares my major; Priya has a mutual connection, so she comes first.
        self.assertEqual(self.suggested_names()[:2], ["Priya Nair", "Connor Kim"])

    def test_shared_interests_count_after_majors(self):
        my_profile = self.me.profile
        my_profile.interests.set([InterestTag.objects.get_or_create(name="Startups")[0]])
        make_student("vlad", "Vlad", "Hoila", ["History"], interests=["Startups"])
        # Connor shares my major (ranks first); Vlad shares an interest; Walter shares nothing.
        self.assertEqual(self.suggested_names(), ["Connor Kim", "Vlad Hoila", "Walter Waverly"])

    def test_people_i_am_already_linked_to_are_not_suggested(self):
        connect(self.me, self.walter)
        Connection.objects.create(from_user=self.connor, to_user=self.me)
        self.assertEqual(self.suggested_names(), [])

    def test_dismissed_suggestions_never_come_back(self):
        self.client.post(reverse("connections:dismiss", args=[self.connor.id]))
        self.assertTrue(DismissedSuggestion.objects.filter(user=self.me, dismissed_user=self.connor).exists())
        self.assertNotIn("Connor Kim", self.suggested_names())
        self.client.post(reverse("connections:dismiss", args=[self.connor.id]))  # twice is harmless
        self.assertEqual(DismissedSuggestion.objects.count(), 1)
        