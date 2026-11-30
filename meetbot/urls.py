from django.urls import path

from meetbot import api

urlpatterns = [
    path("worker/claim/", api.claim, name="meetbot_claim"),
    path("worker/sessions/<int:pk>/status/", api.status, name="meetbot_status"),
    path("worker/sessions/<int:pk>/captions/", api.captions, name="meetbot_captions"),
    path("worker/sessions/<int:pk>/audio/", api.audio, name="meetbot_audio"),
    path("bookings/<int:booking_id>/", api.booking_bot, name="meetbot_booking"),
    path("bookings/<int:booking_id>/consent/", api.booking_consent, name="meetbot_booking_consent"),
    path("bookings/<int:booking_id>/start/", api.booking_bot_start, name="meetbot_booking_start"),
    path("bookings/<int:booking_id>/stop/", api.booking_bot_stop, name="meetbot_booking_stop"),
    path("records/", api.records, name="meetbot_records"),
    path("records/<int:pk>/", api.record_detail, name="meetbot_record"),
    path("sessions/<int:pk>/audio/", api.session_audio, name="meetbot_session_audio"),
    path("care/end/", api.care_end, name="meetbot_care_end"),
]
