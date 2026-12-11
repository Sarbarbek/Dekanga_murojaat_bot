from __future__ import annotations

from aiogram import F, Router, types, html
from aiogram.fsm.context import FSMContext
from aiogram.filters import StateFilter

from app.config import Settings
from app.db import Database
from app.keyboards import (
    admin_answer_kb,
    appeal_mode_kb,
    chek_comment_kb,
    recipient_kb,
    other_services_kb,
    back_kb,
    media_extra_kb,
    contact_kb,
    admin_menu,
    staff_menu,
)
from app.states import ChekStates, MurojaatStates
from app.media_security import MediaSecurityChecker
from app.utils import get_admin_role, is_admin, is_super_admin
import logging
import re

logger = logging.getLogger(__name__)

router = Router(name=__name__)

# Kimga murojaat qilish mumkin
RECIPIENTS = {
    "👨‍💼 Filologiya dekani": "dekan",
    "👨‍💼 Dekan":    "dekan",
    "👩 Talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’ul (ayol-qizlar uchun)": "ayol_hodim",
    "👩 Ayol hodim": "ayol_hodim",
}


# ─── Boshqa xizmatlar ────────────────────────────────────────────────────────

@router.message(F.text == "📌 Boshqa xizmatlar", StateFilter("*"))
async def show_other_services(message: types.Message) -> None:
    await message.answer(
        "📌 <b>Boshqa xizmatlar:</b>\n\n"
        "Kerakli bo'limni tanlang:",
        parse_mode="HTML",
        reply_markup=other_services_kb(),
    )


# ─── To'lov cheklarini taqdim qilish ─────────────────────────────────────────

@router.message(F.text == "💳 To'lov cheklarini taqdim qilish", StateFilter("*"))
async def chek_start(message: types.Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "💳 <b>To'lov cheklarini taqdim qilish</b>\n\n"
        "Guruhingizni kiriting:\n"
        "(masalan: ISE_N-23UA)",
        parse_mode="HTML",
        reply_markup=back_kb(),
    )
    await state.set_state(ChekStates.group_name)


@router.message(ChekStates.group_name)
async def chek_group_name(message: types.Message, state: FSMContext) -> None:
    if message.text in ("⬅️ Ortga", "🔄 Qayta boshlash"):
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    group_input = (message.text or "").strip().upper()
    if not group_input or len(group_input) > 15:
        await message.answer(
            "⚠️ Guruh nomini to'g'ri kiriting (masalan: ISE_N-23UA):"
        )
        return

    await state.update_data(group_name=group_input)
    await message.answer(
        "Ism, familiyangizni to'liq kiriting (masalan: Akbaraliyev Sarbarbek):",
        reply_markup=back_kb(),
    )
    await state.set_state(ChekStates.full_name)


@router.message(ChekStates.full_name)
async def chek_full_name(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer(
            "Guruhingizni kiriting:\n(masalan: ISE_N-23UA)",
            reply_markup=back_kb(),
        )
        await state.set_state(ChekStates.group_name)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    full_name = (message.text or "").strip()
    if len(full_name) < 3:
        await message.answer("⚠️ Iltimos, ism va familiyangizni to'liq kiriting:")
        return

    await state.update_data(full_name=full_name)
    await message.answer(
        "Pasport seriya va raqamingizni (masalan: AD1234567)\n"
        "yoki JSHSHIR (14 ta raqam) ni kiriting:",
        reply_markup=back_kb(),
    )
    await state.set_state(ChekStates.passport_or_pinfl)


@router.message(ChekStates.passport_or_pinfl)
async def chek_passport_or_pinfl(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer(
            "Ism, familiyangizni to'liq kiriting (masalan: Akbaraliyev Sarbarbek):",
            reply_markup=back_kb(),
        )
        await state.set_state(ChekStates.full_name)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    val = re.sub(r"\s+", "", (message.text or "").strip()).upper()
    if not (re.match(r"^[A-Z]{2}\d{7}$", val) or re.match(r"^\d{14}$", val)):
        await message.answer(
            "⚠️ Noto'g'ri format!\n"
            "Pasport (masalan: AD1234567) yoki 14 xonali JSHSHIR kiriting:"
        )
        return

    await state.update_data(passport=val)
    await message.answer(
        "💳 To'lov cheki rasmini (yoki faylini) yuboring:",
        reply_markup=back_kb(),
    )
    await state.set_state(ChekStates.receipt)


@router.message(ChekStates.receipt)
async def chek_receipt(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer(
            "Pasport seriya va raqamingizni (masalan: AD1234567) yoki JSHSHIR (14 ta raqam) ni kiriting:",
            reply_markup=back_kb(),
        )
        await state.set_state(ChekStates.passport_or_pinfl)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    checker = MediaSecurityChecker()
    file_id = None
    file_type = None

    if message.photo:
        photo = message.photo[-1]
        result = checker.check_photo(photo.file_size)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}\n\nIltimos, boshqa rasm yuboring.")
            return
        file_id = photo.file_id
        file_type = "photo"
        doc_name = ""
    elif message.document:
        doc = message.document
        result = checker.check_document(doc.file_name, doc.file_size, doc.mime_type)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}\n\nIltimos, boshqa fayl yuboring.")
            return
        file_id = doc.file_id
        file_type = "document"
        doc_name = doc.file_name or ""
    else:
        await message.answer("⚠️ Iltimos, to'lov cheki rasmini (yoki faylini) yuboring!")
        return

    caption = (message.caption or "").strip()
    await state.update_data(file_id=file_id, file_type=file_type, doc_name=doc_name, caption=caption)
    await message.answer(
        "✍️ Qo'shimcha izoh yozishingiz mumkin (ixtiyoriy)\n"
        "yoki <b>«✅ Shart emas, yuborish»</b> tugmasini bosing:",
        parse_mode="HTML",
        reply_markup=chek_comment_kb(),
    )
    await state.set_state(ChekStates.comment)


@router.message(ChekStates.comment)
async def chek_comment(
    message: types.Message, state: FSMContext,
    db: Database, bot: types.Bot, settings: Settings
) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer(
            "💳 To'lov cheki rasmini (yoki faylini) yuboring:",
            reply_markup=back_kb(),
        )
        await state.set_state(ChekStates.receipt)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    data = await state.get_data()
    if message.text == "✅ Shart emas, yuborish":
        comment = data.get("caption", "")
    elif message.text:
        caption = data.get("caption", "")
        comment = f"{caption}\n{message.text.strip()}".strip() if caption else message.text.strip()
    else:
        await message.answer("Iltimos, izoh matnini yozing yoki «✅ Shart emas, yuborish» tugmasini bosing.")
        return

    full_name  = data.get("full_name", "Noma'lum")
    passport   = data.get("passport", "")
    group_name = data.get("group_name", "Noma'lum")
    file_id    = data.get("file_id")
    file_type  = data.get("file_type", "photo")
    doc_name   = data.get("doc_name", "")

    appeal_id = await db.create_murojaat(
        user_id=message.from_user.id,
        full_name=full_name,
        passport=passport,
        phone="",
        group_name=group_name,
        recipient_key="tolov_cheki",
        body_text=comment if comment else None,
        file_id=file_id,
        file_type=file_type,
    )
    if file_id:
        try:
            import os
            tg_file = await bot.get_file(file_id)
            if tg_file.file_path:
                downloaded = await bot.download_file(tg_file.file_path)
                file_bytes = downloaded.read()
                ext = os.path.splitext(doc_name or tg_file.file_path)[1] or (
                    ".jpg" if file_type == "photo" else ".bin"
                )
                saved_name = doc_name or f"chek_{appeal_id}{ext}"
                await db.save_chek_file(appeal_id, saved_name, file_bytes)
        except Exception as e:
            logger.warning(f"Chek faylini DBga saqlashda xato (#{appeal_id}): {e}")

    logger.info(
        f"Yangi to'lov cheki #{appeal_id} — {full_name} ({group_name}, {message.from_user.id})"
    )

    comment_line = f"\n📝 <b>IZOH:</b> {html.quote(comment)}" if comment else ""
    admin_text = (
        f"💳 <b>YANGI TO'LOV CHEKI</b>\n\n"
        f"👤 <b>F. I. SH:</b> {html.quote(full_name)}\n"
        f"🆔 <b>PASPORT / JSHSHIR:</b> {html.quote(passport)}\n"
        f"👥 <b>GURUH:</b> {html.quote(group_name)}"
        f"{comment_line}"
    )

    targets = list(set(settings.dekan_ids))
    for admin_id in targets:
        try:
            kb = admin_answer_kb(appeal_id)
            if file_type == "photo" and file_id:
                sent_msg = await bot.send_photo(
                    admin_id, file_id, caption=admin_text,
                    parse_mode="HTML", reply_markup=kb
                )
            elif file_type == "document" and file_id:
                sent_msg = await bot.send_document(
                    admin_id, file_id, caption=admin_text,
                    parse_mode="HTML", reply_markup=kb
                )
            else:
                sent_msg = await bot.send_message(
                    admin_id, admin_text, parse_mode="HTML", reply_markup=kb
                )
            await db.save_admin_message(appeal_id, admin_id, sent_msg.message_id)
        except Exception:
            pass

    await message.answer(
        "✅ To'lov chekingiz qabul qilindi!\n"
        "Tekshirilgandan so'ng ushbu bot orqali xabar beriladi.",
        reply_markup=recipient_kb(),
    )
    await state.clear()
    await state.set_state(MurojaatStates.recipient)


# ─── 1. Kimga murojaat? ──────────────────────────────────────────────────────

@router.message(MurojaatStates.recipient)
async def appeal_recipient(message: types.Message, state: FSMContext) -> None:
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer(
            "Kimga murojaat qilmoqchisiz?",
            reply_markup=recipient_kb()
        )
        await state.set_state(MurojaatStates.recipient)
        return

    if message.text not in RECIPIENTS:
        await message.answer(
            "Iltimos, quyidagi tugmalardan birini tanlang:",
            reply_markup=recipient_kb()
        )
        return

    rec_key = RECIPIENTS[message.text]
    await state.update_data(recipient=message.text, recipient_key=rec_key)
    logger.info(
        f"Foydalanuvchi {message.from_user.full_name} ({message.from_user.id}) "
        f"'{message.text}' ga murojaat qilmoqchi."
    )

    await message.answer(
        f"✅ <b>{message.text}</b> tanlandi.\n\n"
        "Murojaat turini tanlang:\n"
        "• <b>📝 Ochiq murojaat</b> — shaxsiy ma'lumotlaringiz bilan\n"
        "• <b>🕵️ Anonim murojaat</b> — shaxsingiz sir saqlangan holda",
        parse_mode="HTML",
        reply_markup=appeal_mode_kb(),
    )
    await state.set_state(MurojaatStates.appeal_mode)


# ─── 1.5. Murojaat turi (Ochiq / Anonim) ────────────────────────────────────

@router.message(MurojaatStates.appeal_mode)
async def appeal_mode_select(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    if message.text == "📝 Ochiq murojaat":
        await state.update_data(is_anonymous=False)
        await message.answer(
            "Guruhingizni kiriting:\n"
            "(masalan: ISE_N-23UA)",
            reply_markup=back_kb(),
        )
        await state.set_state(MurojaatStates.group_name)
        return

    if message.text == "🕵️ Anonim murojaat":
        await state.update_data(
            is_anonymous=True,
            group_name="Anonim",
            full_name="Anonim",
            passport="Anonim",
            phone="Anonim",
        )
        await message.answer(
            "🕵️ <b>Anonim murojaat</b> tanlandi (shaxsingiz sir saqlanadi).\n\n"
            "Murojaatingizni yozib yuboring (yoki rasm/video/hujjat/audio yuboring):",
            parse_mode="HTML",
            reply_markup=back_kb(),
        )
        await state.set_state(MurojaatStates.body)
        return

    await message.answer(
        "Iltimos, quyidagi tugmalardan birini tanlang:",
        reply_markup=appeal_mode_kb(),
    )


# ─── 2. Guruh nomi ───────────────────────────────────────────────────────────

@router.message(MurojaatStates.group_name)
async def appeal_group_name(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer("Murojaat turini tanlang:", reply_markup=appeal_mode_kb())
        await state.set_state(MurojaatStates.appeal_mode)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    group_input = message.text.strip().upper()
    if len(group_input) > 15:
        await message.answer(
            "⚠️ Guruh nomi juda uzun! Iltimos, to'g'ri kiriting (masalan: ISE_N-23UA):"
        )
        return

    await state.update_data(group_name=group_input)
    logger.info(
        f"Foydalanuvchi ({message.from_user.id}) guruh: {group_input}"
    )
    await message.answer(
        "Ism, familiyangizni to'liq kiriting (masalan: Akbaraliyev Sarbarbek):",
        reply_markup=back_kb(),
    )
    await state.set_state(MurojaatStates.full_name)


# ─── 3. Ism-familiya ─────────────────────────────────────────────────────────

@router.message(MurojaatStates.full_name)
async def appeal_full_name(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer("Guruhingizni kiriting:", reply_markup=back_kb())
        await state.set_state(MurojaatStates.group_name)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    await state.update_data(full_name=message.text.strip())
    await message.answer(
        "Rasmiy murojaat uchun pasport seriya va raqamingizni kiriting\n"
        "(masalan: AD1234567):",
        reply_markup=back_kb(),
    )
    await state.set_state(MurojaatStates.passport)


# ─── 4. Pasport ──────────────────────────────────────────────────────────────

@router.message(MurojaatStates.passport)
async def appeal_passport(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer("Ism, familiyangizni kiriting:", reply_markup=back_kb())
        await state.set_state(MurojaatStates.full_name)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    text = re.sub(r'\s+', '', (message.text or "").strip()).upper()
    if not re.match(r'^[A-Z]{2}\d{7}$', text):
        await message.answer(
            "⚠️ Pasport formatini to'g'ri kiriting (masalan: AD1234567):"
        )
        return

    await state.update_data(passport=text)
    await message.answer(
        "Siz bilan bog'lanishimiz uchun telefon raqamingizni yuboring\n"
        "(masalan: 91 123 45 67):",
        reply_markup=contact_kb(),
    )
    await state.set_state(MurojaatStates.phone)


# ─── 5. Telefon ──────────────────────────────────────────────────────────────

@router.message(MurojaatStates.phone)
async def appeal_phone(message: types.Message, state: FSMContext) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer("Pasport seriya va raqamingizni kiriting:", reply_markup=back_kb())
        await state.set_state(MurojaatStates.passport)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    phone = ""
    if message.contact:
        phone = message.contact.phone_number
        if not phone.startswith('+'):
            phone = '+' + phone
    else:
        text_phone = re.sub(r'\D', '', (message.text or "").strip())
        if len(text_phone) == 9:
            phone = f"+998{text_phone}"
        elif len(text_phone) == 12 and text_phone.startswith("998"):
            phone = f"+{text_phone}"
        else:
            await message.answer(
                "⚠️ Telefon raqamini 9 ta raqam shaklida kiriting\n"
                "(masalan: 91 123 45 67) yoki pastdagi tugmadan foydalaning:"
            )
            return

    await state.update_data(phone=phone)
    await message.answer(
        "Murojaatingizni yozib yuboring (yoki rasm/video/hujjat/audio yuboring):",
        reply_markup=back_kb(),
    )
    await state.set_state(MurojaatStates.body)


# ─── 6. Murojaat matni / media ───────────────────────────────────────────────

@router.message(MurojaatStates.body)
async def appeal_body(
    message: types.Message, state: FSMContext,
    db: Database, bot: types.Bot, settings: Settings
) -> None:
    if message.text == "⬅️ Ortga":
        data = await state.get_data()
        if data.get("is_anonymous"):
            await message.answer("Murojaat turini tanlang:", reply_markup=appeal_mode_kb())
            await state.set_state(MurojaatStates.appeal_mode)
        else:
            await message.answer(
                "Telefon raqamingizni yuboring:", reply_markup=contact_kb()
            )
            await state.set_state(MurojaatStates.phone)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    # Link tekshiruvi (faqat matndagi)
    if message.text:
        has_link = any(
            entity.type in ["url", "text_link"]
            for entity in (message.entities or [])
        )
        if has_link:
            await message.answer(
                "⚠️ Murojaat matnida linklardan foydalanish taqiqlangan. "
                "Iltimos, faqat matn yuboring."
            )
            return

    checker = MediaSecurityChecker()
    file_id   = None
    file_type = "text"

    if message.photo:
        photo = message.photo[-1]
        result = checker.check_photo(photo.file_size)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}\n\nIltimos, boshqa rasm yuboring.")
            return
        caption_result = checker.check_caption(message.caption, message.caption_entities)
        if not caption_result.is_safe:
            await message.answer(f"⚠️ {caption_result.reason}")
            return
        file_id, file_type = photo.file_id, "photo"

    elif message.video:
        video = message.video
        result = checker.check_video(video.file_size, video.duration)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}\n\nIltimos, boshqa video yuboring.")
            return
        caption_result = checker.check_caption(message.caption, message.caption_entities)
        if not caption_result.is_safe:
            await message.answer(f"⚠️ {caption_result.reason}")
            return
        file_id, file_type = video.file_id, "video"

    elif message.document:
        doc = message.document
        result = checker.check_document(doc.file_name, doc.file_size, doc.mime_type)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}")
            return
        caption_result = checker.check_caption(message.caption, message.caption_entities)
        if not caption_result.is_safe:
            await message.answer(f"⚠️ {caption_result.reason}")
            return
        file_id, file_type = doc.file_id, "document"

    elif message.audio:
        audio = message.audio
        result = checker.check_audio(audio.file_size)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}")
            return
        file_id, file_type = audio.file_id, "audio"

    elif message.voice:
        voice = message.voice
        result = checker.check_voice(voice.file_size)
        if not result.is_safe:
            await message.answer(f"⚠️ {result.reason}")
            return
        file_id, file_type = voice.file_id, "voice"

    elif any([message.video_note, message.sticker, message.animation]):
        await message.answer(
            "⚠️ Kechirasiz, murojaat uchun ushbu turdagi fayllar qabul qilinmaydi."
        )
        return

    if file_id:
        await state.update_data(
            file_id=file_id, file_type=file_type,
            temp_body=message.caption or ""
        )
        await message.answer(
            "Media qabul qilindi. Qo'shimcha izoh yozasizmi yoki shundayligicha yuborasizmi?",
            reply_markup=media_extra_kb()
        )
        await state.set_state(MurojaatStates.confirm_media)
    else:
        if not message.text:
            await message.answer(
                "Iltimos, murojaat matnini yozing yoki media yuboring."
            )
            return
        await state.update_data(body_text=message.text.strip())
        await _finish_appeal(message, state, db, bot, settings)


# ─── 7. Media tasdiqlash ─────────────────────────────────────────────────────

@router.message(MurojaatStates.confirm_media)
async def appeal_confirm_media(
    message: types.Message, state: FSMContext,
    db: Database, bot: types.Bot, settings: Settings
) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer("Murojaat matnini yozing yoki media yuboring:", reply_markup=back_kb())
        await state.set_state(MurojaatStates.body)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return

    data = await state.get_data()
    if message.text == "✅ Shart emas, yuborish":
        temp_body = data.get("temp_body", "")
        body_text = temp_body or f"{data.get('file_type', 'fayl').capitalize()} yuborildi."
        await state.update_data(body_text=body_text)
        await _finish_appeal(message, state, db, bot, settings)
    elif message.text == "✍️ Izoh yozish":
        await message.answer("Media uchun izohingizni kiriting:", reply_markup=back_kb())
        await state.set_state(MurojaatStates.media_comment)
    else:
        await message.answer("Iltimos, tugmalardan birini tanlang:", reply_markup=media_extra_kb())


# ─── 8. Media izoh ───────────────────────────────────────────────────────────

@router.message(MurojaatStates.media_comment)
async def appeal_media_comment(
    message: types.Message, state: FSMContext,
    db: Database, bot: types.Bot, settings: Settings
) -> None:
    if message.text == "⬅️ Ortga":
        await message.answer(
            "Media qabul qilindi. Qo'shimcha izoh yozasizmi?",
            reply_markup=media_extra_kb()
        )
        await state.set_state(MurojaatStates.confirm_media)
        return
    if message.text == "🔄 Qayta boshlash":
        await state.clear()
        await message.answer("Kimga murojaat qilmoqchisiz?", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
        return
    if not message.text:
        await message.answer("Iltimos, izoh matnini yozing.")
        return

    data = await state.get_data()
    temp_body    = data.get("temp_body", "")
    extra_comment = message.text.strip()
    combined_body = f"{temp_body}\n\nIzoh: {extra_comment}" if temp_body else extra_comment
    await state.update_data(body_text=combined_body)
    await _finish_appeal(message, state, db, bot, settings)


# ─── Finish ──────────────────────────────────────────────────────────────────

async def _finish_appeal(
    message: types.Message, state: FSMContext,
    db: Database, bot: types.Bot, settings: Settings
) -> None:
    data = await state.get_data()

    full_name   = data.get("full_name",   "Noma'lum").upper()
    passport    = data.get("passport",    "Noma'lum").upper()
    phone       = data.get("phone",       "Noma'lum")
    group_name  = data.get("group_name",  "Noma'lum").upper()
    rec_key     = data.get("recipient_key", "dekan")
    rec_name    = data.get("recipient",   "👨‍💼 Filologiya dekani").upper()
    file_id     = data.get("file_id")
    file_type   = data.get("file_type",   "text")
    body_text   = data.get("body_text",   "")

    appeal_id = await db.create_murojaat(
        user_id=message.from_user.id,
        full_name=full_name,
        passport=passport,
        phone=phone,
        group_name=group_name,
        recipient_key=rec_key,
        body_text=body_text if body_text else None,
        file_id=file_id,
        file_type=file_type,
    )
    logger.info(
        f"Yangi murojaat #{appeal_id} — {full_name} ({message.from_user.id}) "
        f"→ {rec_name}"
    )

    if data.get("is_anonymous"):
        tg_name = html.quote(message.from_user.full_name or "Noma'lum")
        tg_uname = f" (@{html.quote(message.from_user.username)})" if message.from_user.username else ""
        super_admin_text = (
            f"📩 <b>YANGI ANONIM MUROJAAT</b>\n\n"
            f"🕵️ <b>TUR:</b> Anonim murojaat\n"
            f"👤 <b>TELEGRAM PROFIL:</b> {tg_name}{tg_uname}\n"
            f"🆔 <b>TELEGRAM ID:</b> <code>{message.from_user.id}</code>\n"
            f"📌 <b>KIMGA:</b> {html.quote(rec_name)}\n\n"
            f"📝 <b>MATN:</b> {html.quote(body_text) if body_text else '(MEDIA)'}"
        )
        staff_text = (
            f"📩 <b>YANGI ANONIM MUROJAAT</b>\n\n"
            f"🕵️ <b>TUR:</b> Anonim murojaat\n"
            f"📌 <b>KIMGA:</b> {html.quote(rec_name)}\n\n"
            f"📝 <b>MATN:</b> {html.quote(body_text) if body_text else '(MEDIA)'}"
        )
    else:
        open_text = (
            f"📩 <b>YANGI MUROJAAT</b>\n\n"
            f"👤 <b>F. I. SH:</b> {html.quote(full_name)}\n"
            f"🆔 <b>PASPORT:</b> {html.quote(passport)}\n"
            f"📞 <b>TEL:</b> {html.quote(phone)}\n"
            f"👥 <b>GURUH:</b> {html.quote(group_name)}\n"
            f"📌 <b>KIMGA:</b> {html.quote(rec_name)}\n\n"
            f"📝 <b>MATN:</b> {html.quote(body_text) if body_text else '(MEDIA)'}"
        )
        super_admin_text = open_text
        staff_text = open_text

    # Kimga yuborish aniqlanadi
    if rec_key == "dekan":
        targets = list(set(settings.dekan_ids + settings.super_admin_ids))
    else:  # ayol_hodim
        targets = list(set(settings.ayol_hodim_ids + settings.super_admin_ids))

    for admin_id in targets:
        msg_text = super_admin_text if admin_id in settings.super_admin_ids else staff_text
        try:
            kb = admin_answer_kb(appeal_id)
            if file_id:
                send_map = {
                    "photo":    bot.send_photo,
                    "video":    bot.send_video,
                    "document": bot.send_document,
                    "audio":    bot.send_audio,
                    "voice":    bot.send_voice,
                }
                sender = send_map.get(file_type)
                if sender:
                    sent_msg = await sender(
                        admin_id, file_id, caption=msg_text,
                        parse_mode="HTML", reply_markup=kb
                    )
                else:
                    sent_msg = await bot.send_message(
                        admin_id, msg_text, parse_mode="HTML", reply_markup=kb
                    )
            else:
                sent_msg = await bot.send_message(
                    admin_id, msg_text, parse_mode="HTML", reply_markup=kb
                )
            await db.save_admin_message(appeal_id, admin_id, sent_msg.message_id)
        except Exception:
            pass

    await message.answer(
        "✅ Murojaatingiz qabul qilindi!\n"
        "Javob 3 ish kunida ushbu bot orqali yuboriladi.",
        reply_markup=recipient_kb(),
    )
    await state.clear()
    await state.set_state(MurojaatStates.recipient)


# ─── Fallback ────────────────────────────────────────────────────────────────

@router.message(StateFilter("*"))
async def catch_all_handler(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    if is_admin(settings, message.from_user.id):
        role = get_admin_role(settings, message.from_user.id)
        menu = admin_menu() if is_super_admin(settings, message.from_user.id) else staff_menu(role)
        await message.answer("Noma'lum buyruq. Menyudan foydalaning:", reply_markup=menu)
    else:
        await state.clear()
        await state.set_state(MurojaatStates.recipient)
        await message.answer(
            "Tushunarsiz xabar. Kimga murojaat qilmoqchisiz?",
            reply_markup=recipient_kb()
        )
