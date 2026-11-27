"""Iranian banks a client or therapist can choose for a payout account."""

import re

# code, Persian name, IBAN bank code, card prefixes
IRANIAN_BANKS = (
    ("melli", "بانک ملی ایران", "017", ("603799",)),
    ("sepah", "بانک سپه", "015", ("589210",)),
    ("tejarat", "بانک تجارت", "018", ("627353",)),
    ("mellat", "بانک ملت", "012", ("610433",)),
    ("saderat", "بانک صادرات ایران", "019", ("603769",)),
    ("keshavarzi", "بانک کشاورزی", "016", ("603770",)),
    ("maskan", "بانک مسکن", "014", ("628023",)),
    ("refah", "بانک رفاه کارگران", "013", ("589463",)),
    ("pasargad", "بانک پاسارگاد", "057", ("502229", "639347")),
    ("parsian", "بانک پارسیان", "054", ("622106", "627884")),
    ("eghtesad", "بانک اقتصاد نوین", "055", ("627412",)),
    ("saman", "بانک سامان", "056", ("621986",)),
    ("sarmayeh", "بانک سرمایه", "058", ("639607",)),
    ("sina", "بانک سینا", "059", ("639346",)),
    ("shahr", "بانک شهر", "061", ("502806", "504706")),
    ("dey", "بانک دی", "066", ("502938",)),
    ("ayandeh", "بانک آینده", "062", ("636214",)),
    ("gardeshgari", "بانک گردشگری", "064", ("505416",)),
    ("iranzamin", "بانک ایران زمین", "069", ("505785",)),
    ("khavarmiane", "بانک خاورمیانه", "078", ("585947",)),
    ("mehr", "بانک قرض‌الحسنه مهر ایران", "060", ("606373",)),
    ("resalat", "بانک قرض‌الحسنه رسالت", "070", ("504172",)),
    ("post", "پست بانک ایران", "021", ("627760",)),
    ("tosee", "بانک توسعه تعاون", "022", ("502908",)),
    ("karafarin", "بانک کارآفرین", "053", ("627488", "502910")),
    ("sanat", "بانک صنعت و معدن", "011", ("627961",)),
    ("melal", "مؤسسه اعتباری ملل", "075", ("606256",)),
    ("tosee_saderat", "بانک توسعه صادرات ایران", "020", ("627648", "207177")),
    ("iran_venezuela", "بانک مشترک ایران و ونزوئلا", "095", ("581874",)),
)


class BankAccountError(Exception):
    pass


def bank_choices():
    return [(code, name) for code, name, _iban, _cards in IRANIAN_BANKS]


def bank_options():
    return [{"code": code, "name": name} for code, name, _iban, _cards in IRANIAN_BANKS]


def find_bank(code):
    return next((row for row in IRANIAN_BANKS if row[0] == code), None)


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def _digits(value):
    return re.sub(r"\D", "", str(value or "").translate(_DIGITS))


def _iban(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").translate(_DIGITS).upper())


def luhn_ok(number):
    total = 0
    for index, char in enumerate(reversed(number)):
        digit = int(char)
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def normalize_bank_account(*, bank, holder, iban, account_number, card_number):
    row = find_bank(bank)
    if row is None:
        raise BankAccountError("بانک را از فهرست بانک‌های ایران انتخاب کنید.")
    holder = str(holder or "").strip()
    if not holder:
        raise BankAccountError("صاحب حساب را بنویسید.")
    account_number = _digits(account_number)
    if not re.fullmatch(r"\d{5,20}", account_number):
        raise BankAccountError("شماره حساب باید ۵ تا ۲۰ رقم باشد.")
    card_number = _digits(card_number)
    if not re.fullmatch(r"\d{16}", card_number) or not luhn_ok(card_number):
        raise BankAccountError("شماره کارت معتبر نیست.")
    if not card_number.startswith(row[3]):
        raise BankAccountError("شماره کارت با بانک انتخاب‌شده یکی نیست.")
    text = _iban(iban)
    if not re.fullmatch(r"IR\d{24}", text):
        raise BankAccountError("شماره شبا معتبر نیست.")
    moved = text[4:] + text[:4]
    digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in moved)
    if int(digits) % 97 != 1:
        raise BankAccountError("شماره شبا معتبر نیست.")
    if text[4:7] != row[2]:
        raise BankAccountError("شبا با بانک انتخاب‌شده یکی نیست.")
    return {
        "bank": row[0],
        "bank_name": row[1],
        "holder": holder[:80],
        "iban": text,
        "account_number": account_number,
        "card_number": card_number,
    }
