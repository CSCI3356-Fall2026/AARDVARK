from django.urls import path
from . import reports, views
app_name='notifications'
urlpatterns=[path('',views.index,name='index'),path('updates/',views.updates,name='updates'),path('read-all/',views.read_all,name='read_all'),path('<int:pk>/read/',views.read,name='read')]

urlpatterns.append(path("report/<slug:kind>/<int:pk>/", reports.submit, name="report"))
