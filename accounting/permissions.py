from accounting.models import Wallet
from clinics.models import Clinic
from clinics.permissions import scope_ids


def owns_wallet(user, wallet):
    if wallet.owner_type == Wallet.Owner.CLIENT and wallet.owner_user_id == user.id:
        return True
    if wallet.owner_type == Wallet.Owner.THERAPIST and wallet.owner_user_id == user.id:
        return True
    if wallet.owner_type == Wallet.Owner.CLINIC:
        ids = scope_ids(user)
        if user.is_superuser:
            return True
        return ids is not None and wallet.owner_clinic_id in ids
    return False


def clinic_wallet_ids(user):
    if user.is_superuser:
        return None
    ids = scope_ids(user)
    if not ids:
        return []
    return list(
        Wallet.objects.filter(
            owner_type=Wallet.Owner.CLINIC,
            owner_clinic_id__in=ids,
            owner_clinic__is_system=False,
            owner_clinic__clinic_type=Clinic.Type.STANDARD,
        ).values_list("pk", flat=True)
    )
