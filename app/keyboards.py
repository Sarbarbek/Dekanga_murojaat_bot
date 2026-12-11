from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)


# ─── Foydalanuvchi klaviaturalari ───────────────────────────────────────────

def recipient_kb() -> ReplyKeyboardMarkup:
    """Kimga murojaat qilish tanlash klaviaturasi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="👨‍💼 Filologiya dekani")],
            [KeyboardButton(text="👩 Talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’ul (ayol-qizlar uchun)")],
            [KeyboardButton(text="💳 To'lov cheklarini taqdim qilish")],
            [KeyboardButton(text="📌 Boshqa xizmatlar")],
            [KeyboardButton(text="🔄 Qayta boshlash")],
        ],
        resize_keyboard=True,
    )


def other_services_kb() -> InlineKeyboardMarkup:
    """Boshqa xizmatlar uchun havola tugmalari."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💳 KONTRAKT MASALALARI", url="https://t.me/buxgalteriyanmkiutbot")],
            [InlineKeyboardButton(text="🌐 cabinet.kiut.uz", url="https://cabinet.kiut.uz/ru/auth/login")],
            [InlineKeyboardButton(text="📝 Qayta topshirish (RETAKE) imtihonlar", url="https://t.me/retake_imtihonlar_vaqtlari_bot")],
            [InlineKeyboardButton(text="🎓 QABUL BO'LIMI", url="https://t.me/kiut_nm_admission")],
        ]
    )


def appeal_mode_kb() -> ReplyKeyboardMarkup:
    """Ochiq yoki anonim murojaat tanlash klaviaturasi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📝 Ochiq murojaat"), KeyboardButton(text="🕵️ Anonim murojaat")],
            [KeyboardButton(text="⬅️ Ortga"), KeyboardButton(text="🔄 Qayta boshlash")],
        ],
        resize_keyboard=True,
    )


def back_kb() -> ReplyKeyboardMarkup:
    """'Ortga' va 'Qayta boshlash' tugmali klaviatura."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⬅️ Ortga")],
            [KeyboardButton(text="🔄 Qayta boshlash")],
        ],
        resize_keyboard=True,
    )


def contact_kb() -> ReplyKeyboardMarkup:
    """Telefon raqami va kontakt yuborish tugmasi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📱 Kontaktni yuborish", request_contact=True)],
            [KeyboardButton(text="⬅️ Ortga"), KeyboardButton(text="🔄 Qayta boshlash")],
        ],
        resize_keyboard=True,
    )


def chek_comment_kb() -> ReplyKeyboardMarkup:
    """To'lov cheki uchun ixtiyoriy izoh klaviaturasi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="✅ Shart emas, yuborish")],
            [KeyboardButton(text="⬅️ Ortga"), KeyboardButton(text="🔄 Qayta boshlash")],
        ],
        resize_keyboard=True,
    )


def media_extra_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="✅ Shart emas, yuborish")],
            [KeyboardButton(text="✍️ Izoh yozish")],
            [KeyboardButton(text="⬅️ Ortga"), KeyboardButton(text="🔄 Qayta boshlash")],
        ],
        resize_keyboard=True,
    )


# ─── Admin klaviaturalari ───────────────────────────────────────────────────

def admin_menu() -> ReplyKeyboardMarkup:
    """Super Admin uchun menyu."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📊 Statistika"), KeyboardButton(text="🔍 Qidiruv")],
            [KeyboardButton(text="🗂 Murojaatlar (Yangi)"), KeyboardButton(text="✅ Murojaatlar (Javob berilgan)")],
            [KeyboardButton(text="📥 Umumiy holatni yuklab olish"), KeyboardButton(text="👥 Foydalanuvchilar")],
            [KeyboardButton(text="📢 Xabar yuborish"), KeyboardButton(text="🕵️ Admin faolligi")],
            [KeyboardButton(text="💳 To'lov cheklari hisoboti"), KeyboardButton(text="🗑 Murojaat o'chirish")],
            [KeyboardButton(text="💾 Zahira nusxa (Backup)"), KeyboardButton(text="📥 Ma'lumotni tiklash (Restore)")],
            [KeyboardButton(text="⚙️ Bot holati"), KeyboardButton(text="📋 Loglarni yuklash")],
        ],
        resize_keyboard=True,
    )


def staff_menu(role: str | None = None) -> ReplyKeyboardMarkup:
    """Dekan va ayol hodim uchun menyu."""
    rows = [
        [KeyboardButton(text="🗂 Murojaatlar (Yangi)"), KeyboardButton(text="✅ Murojaatlar (Javob berilgan)")],
        [KeyboardButton(text="📥 Umumiy holatni yuklab olish"), KeyboardButton(text="👥 Foydalanuvchilar")],
    ]
    if role == "dekan":
        rows.append([KeyboardButton(text="💳 To'lov cheklari hisoboti")])
    rows.append([KeyboardButton(text="🔄 Qayta boshlash")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def admin_answer_kb(appeal_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✍️ Javob berish", callback_data=f"answer:{appeal_id}")]
        ]
    )


def admin_answered_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ (Javob berilgan)", callback_data="answered_noop")]
        ]
    )


ADMIN_DIRECTORY: dict[int, str] = {
    7513652221: "Xumoyun",
    365271248:  "Elmurod",
    6369780293: "Abdullatif",
    1786453315: "Muxtasar",
}


def admin_activity_pager_kb(
    admin_id: int | None, offset: int, limit: int
) -> InlineKeyboardMarkup:
    prev_offset = max(0, offset - limit)
    next_offset = offset + limit
    filter_id = admin_id if admin_id is not None else 0

    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"act:{filter_id}:{prev_offset}"),
            InlineKeyboardButton(text="➡️ Keyingi", callback_data=f"act:{filter_id}:{next_offset}"),
        ]
    ]

    # Adminlarni tanlash tugmalari (2 tadan qatorda)
    admin_buttons = [
        InlineKeyboardButton(
            text=f"{'✅ ' if admin_id == aid else '👤 '}{name} ({aid})",
            callback_data=f"act:{aid}:0",
        )
        for aid, name in ADMIN_DIRECTORY.items()
    ]
    for i in range(0, len(admin_buttons), 2):
        rows.append(admin_buttons[i:i + 2])

    rows.append([
        InlineKeyboardButton(text="📋 Barchasi", callback_data="act:0:0"),
        InlineKeyboardButton(text="🔍 ID kiritish", callback_data="act_search"),
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_list_pager_kb(status: str, offset: int, limit: int) -> InlineKeyboardMarkup:
    prev_offset = max(0, offset - limit)
    next_offset = offset + limit
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"list:{status}:{prev_offset}"),
                InlineKeyboardButton(text="➡️ Keyingi",  callback_data=f"list:{status}:{next_offset}"),
            ]
        ]
    )


def broadcast_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Tasdiqlash",  callback_data="broadcast:confirm"),
                InlineKeyboardButton(text="❌ Bekor qilish", callback_data="broadcast:cancel"),
            ]
        ]
    )


def users_list_pager_kb(offset: int, limit: int, total: int) -> InlineKeyboardMarkup:
    prev_offset = max(0, offset - limit)
    next_offset = offset + limit
    buttons = []
    if offset > 0:
        buttons.append(InlineKeyboardButton(text="⬅️ Oldingi", callback_data=f"users_list:{prev_offset}"))
    if next_offset < total:
        buttons.append(InlineKeyboardButton(text="➡️ Keyingi",  callback_data=f"users_list:{next_offset}"))
    return InlineKeyboardMarkup(inline_keyboard=[buttons] if buttons else [])
