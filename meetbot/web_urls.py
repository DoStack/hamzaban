from django.urls import path

from meetbot import views

urlpatterns = [
    path("calendar/connect/", views.calendar_connect, name="meetbot_calendar_connect"),
    path("calendar/callback/", views.calendar_callback, name="meetbot_calendar_callback"),
]
