class PaymentUnavailable(Exception):
    pass


class PaymentProvider:
    code = ""

    def initiate_payment(self, deposit):
        raise PaymentUnavailable("درگاه پرداخت وصل نیست.")

    def verify_payment(self, deposit):
        raise PaymentUnavailable("درگاه پرداخت وصل نیست.")

    def handle_callback(self, payload):
        raise PaymentUnavailable("درگاه پرداخت وصل نیست.")

    def normalize_provider_status(self, raw):
        return "UNAVAILABLE"


class UnavailableIPG(PaymentProvider):
    code = "ipg"


def ipg_is_on():
    from constants.services import get_config

    try:
        return bool(get_config("WALLET_IPG_ENABLED"))
    except Exception:
        return False


def start_ipg(deposit=None):
    if not ipg_is_on():
        raise PaymentUnavailable("درگاه پرداخت هنوز فعال نیست.")
    return UnavailableIPG().initiate_payment(deposit)
