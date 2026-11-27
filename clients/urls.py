from django.urls import path

from therapy.views import client_payments, client_reminders, client_sessions, complete_task

from .views import affiliate_account, client_profile

urlpatterns = [
    path("", client_profile, name="client_profile"),
    path("account/", client_profile, name="client_account"),
    path("sessions/", client_sessions, name="client_sessions"),
    path("payments/", client_payments, name="client_payments"),
    path("affiliate/", affiliate_account, name="client_affiliate"),
    path("wallet/", client_profile, name="client_wallet"),
    path("bank/", client_profile, name="client_bank"),
    path("notifications/", client_reminders, name="client_reminders"),
    path("notifications/<int:task_id>/done/", complete_task, name="client_complete_task"),
]
