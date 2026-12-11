from aiogram.fsm.state import State, StatesGroup


class MurojaatStates(StatesGroup):
    recipient    = State()   # Kimga murojaat: dekan / ayol_hodim
    appeal_mode  = State()   # Ochiq yoki anonim murojaat
    group_name   = State()   # Guruh kiritish
    full_name    = State()   # F.I.SH
    passport     = State()   # Pasport seriya va raqami
    phone        = State()   # Telefon raqami
    body         = State()   # Murojaat matni yoki media
    confirm_media = State()  # Mediani tasdiqlash yoki izoh yozish
    media_comment = State()  # Media uchun izoh yozish holati


class ChekStates(StatesGroup):
    group_name        = State()   # Guruh kiritish
    full_name         = State()   # F.I.SH to'liq
    passport_or_pinfl = State()   # Pasport seriya yoki JSHSHIR
    receipt           = State()   # To'lov cheki rasmi/fayli
    comment           = State()   # Qo'shimcha izoh (ixtiyoriy)


class AdminAnswerStates(StatesGroup):
    waiting_answer = State()


class AdminSearchStates(StatesGroup):
    waiting_query = State()


class AdminBroadcastStates(StatesGroup):
    waiting_message   = State()
    confirm_broadcast = State()


class AdminBackupStates(StatesGroup):
    waiting_restore_file = State()


class AdminActivityStates(StatesGroup):
    waiting_admin_id = State()


class AdminDeleteStates(StatesGroup):
    waiting_ids = State()
