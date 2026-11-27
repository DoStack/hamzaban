import json
from decimal import Decimal, InvalidOperation

VALUE_TYPES = ("boolean", "integer", "decimal", "string", "json")
REWARD_TRIGGER = "SESSION_COMPLETED_AND_PAID"

DEFAULTS = (
    {
        "key": "AFFILIATE_ENABLED",
        "value": "true",
        "value_type": "boolean",
        "description": "فعال بودن کمیسیون معرفی",
        "category": "affiliate",
    },
    {
        "key": "AFFILIATE_COMMISSION_PERCENT",
        "value": "10",
        "value_type": "decimal",
        "description": "درصد کمیسیون از مبلغ جلسه",
        "category": "affiliate",
    },
    {
        "key": "AFFILIATE_MAX_COMMISSION_USD",
        "value": "1.00",
        "value_type": "decimal",
        "description": "سقف کمیسیون هر جلسه به دلار",
        "category": "affiliate",
    },
    {
        "key": "AFFILIATE_COMMISSION_PER_SESSION",
        "value": "true",
        "value_type": "boolean",
        "description": "کمیسیون برای هر جلسهٔ واجد شرایط",
        "category": "affiliate",
    },
    {
        "key": "AFFILIATE_MINIMUM_PAYOUT",
        "value": "0",
        "value_type": "decimal",
        "description": "حداقل مبلغ برای پرداخت",
        "category": "affiliate",
    },
    {
        "key": "AFFILIATE_REWARD_TRIGGER",
        "value": REWARD_TRIGGER,
        "value_type": "string",
        "description": "شرط ثبت کمیسیون",
        "category": "affiliate",
    },
    {
        "key": "USD_TO_TOMAN_RATE",
        "value": "",
        "value_type": "decimal",
        "description": "نرخ یک دلار به تومان. سقف ریالی = سقف دلاری × این نرخ × ۱۰.",
        "category": "affiliate",
    },
    {
        "key": "USD_TO_EUR_RATE",
        "value": "",
        "value_type": "decimal",
        "description": "نرخ یک دلار به یورو. تا وقتی خالی است کمیسیون یورویی منتظر محاسبه می‌ماند.",
        "category": "affiliate",
    },
    {
        "key": "AFFILIATE_CURRENCY",
        "value": "USD",
        "value_type": "string",
        "description": "ارز پرداخت کمیسیون",
        "category": "affiliate",
    },
    {"key": "WALLET_ENABLED", "value": "true", "value_type": "boolean", "description": "فعال بودن کیف پول", "category": "wallet"},
    {"key": "WALLET_DEPOSIT_ENABLED", "value": "true", "value_type": "boolean", "description": "فعال بودن واریز", "category": "wallet"},
    {"key": "WALLET_WITHDRAWAL_ENABLED", "value": "true", "value_type": "boolean", "description": "فعال بودن برداشت", "category": "wallet"},
    {"key": "WALLET_INTERNAL_TRANSFER_ENABLED", "value": "true", "value_type": "boolean", "description": "فعال بودن انتقال داخلی برای سرویس‌های مجاز", "category": "wallet"},
    {"key": "WALLET_MIN_DEPOSIT_IRR", "value": "0", "value_type": "decimal", "description": "حداقل واریز تومانی", "category": "wallet"},
    {"key": "WALLET_MIN_WITHDRAWAL_IRR", "value": "0", "value_type": "decimal", "description": "حداقل برداشت تومانی", "category": "wallet"},
    {"key": "WALLET_MAX_WITHDRAWAL_IRR", "value": "0", "value_type": "decimal", "description": "سقف برداشت تومانی. صفر یعنی بدون سقف.", "category": "wallet"},
    {"key": "WALLET_WITHDRAWAL_APPROVAL_REQUIRED", "value": "true", "value_type": "boolean", "description": "برداشت بدون تأیید مدیر پرداخت نمی‌شود", "category": "wallet"},
    {"key": "WALLET_OFFLINE_DEPOSIT_ENABLED", "value": "true", "value_type": "boolean", "description": "واریز آفلاین", "category": "wallet"},
    {"key": "WALLET_OFFLINE_WITHDRAWAL_ENABLED", "value": "true", "value_type": "boolean", "description": "برداشت آفلاین", "category": "wallet"},
    {"key": "WALLET_IPG_ENABLED", "value": "false", "value_type": "boolean", "description": "روشن یا خاموش بودن درگاه پرداخت", "category": "wallet"},
    {"key": "WALLET_BANK_SERVICE_ENABLED", "value": "false", "value_type": "boolean", "description": "سرویس بانکی هنوز وصل نیست", "category": "wallet"},
    {"key": "WALLET_DEFAULT_CURRENCY", "value": "IRR", "value_type": "string", "description": "ارز پیش‌فرض کیف", "category": "wallet"},
    {"key": "WALLET_AFFILIATE_CREDIT_ENABLED", "value": "false", "value_type": "boolean", "description": "واریز خودکار کمیسیون معرفی هنوز خاموش است", "category": "wallet"},
    {"key": "WALLET_BOOKING_SETTLEMENT_ENABLED", "value": "false", "value_type": "boolean", "description": "تسویه خودکار رسید رزرو هنوز خاموش است", "category": "wallet"},
    {"key": "HAMZABAN_BANK_NAME", "value": "", "value_type": "string", "description": "نام بانک برای واریز آفلاین. خالی یعنی اعلام نشده.", "category": "wallet"},
    {"key": "HAMZABAN_BANK_IBAN", "value": "", "value_type": "string", "description": "شبای واریز. خالی یعنی اعلام نشده.", "category": "wallet"},
)


class ConfigError(ValueError):
    pass


def _decimal(raw):
    try:
        return Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as error:
        raise ConfigError("مقدار اعشاری معتبر نیست.") from error


def canonicalize(key, value_type, raw):
    if value_type not in VALUE_TYPES:
        raise ConfigError("نوع مقدار شناخته‌شده نیست.")
    text = "" if raw is None else str(raw).strip()
    if value_type == "boolean":
        if text.lower() not in {"true", "false", "1", "0", "yes", "no"}:
            raise ConfigError("مقدار بولی باید true یا false باشد.")
        return "true" if text.lower() in {"true", "1", "yes"} else "false"
    if value_type == "integer":
        if not text or not text.lstrip("-").isdigit():
            raise ConfigError("مقدار صحیح معتبر نیست.")
        return str(int(text))
    if value_type == "decimal":
        if key in {"USD_TO_TOMAN_RATE", "USD_TO_EUR_RATE"} and text == "":
            return ""
        if text == "":
            raise ConfigError("مقدار اعشاری لازم است.")
        number = _decimal(text)
        if key == "AFFILIATE_COMMISSION_PERCENT" and not Decimal(0) <= number <= Decimal(100):
            raise ConfigError("درصد باید بین ۰ و ۱۰۰ باشد.")
        if key in {"AFFILIATE_MAX_COMMISSION_USD", "AFFILIATE_MINIMUM_PAYOUT"} and number < 0:
            raise ConfigError("مبلغ نمی‌تواند منفی باشد.")
        if key.startswith("WALLET_") and number < 0:
            raise ConfigError("مبلغ نمی‌تواند منفی باشد.")
        if key in {"USD_TO_TOMAN_RATE", "USD_TO_EUR_RATE"} and number <= 0:
            raise ConfigError("نرخ تبدیل باید مثبت باشد.")
        return format(number, "f")
    if value_type == "json":
        try:
            return json.dumps(json.loads(text or "null"), ensure_ascii=False, separators=(",", ":"))
        except json.JSONDecodeError as error:
            raise ConfigError("JSON معتبر نیست.") from error
    if key == "AFFILIATE_REWARD_TRIGGER" and text != REWARD_TRIGGER:
        raise ConfigError("شرط کمیسیون شناخته‌شده نیست.")
    if key == "AFFILIATE_CURRENCY" and not text:
        raise ConfigError("ارز لازم است.")
    if key == "WALLET_DEFAULT_CURRENCY" and text not in {"IRR", "USD", "EUR"}:
        raise ConfigError("ارز پیش‌فرض شناخته‌شده نیست.")
    return text


def parse(value_type, raw):
    text = "" if raw is None else str(raw).strip()
    if value_type == "boolean":
        return text == "true"
    if value_type == "integer":
        return int(text)
    if value_type == "decimal":
        return None if text == "" else Decimal(text)
    if value_type == "json":
        return json.loads(text or "null")
    return text
