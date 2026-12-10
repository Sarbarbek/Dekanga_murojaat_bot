from aiogram import F, Router, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext

from app.config import Settings
from app.keyboards import admin_menu, staff_menu, recipient_kb
from app.states import MurojaatStates
from app.utils import is_admin, is_super_admin, get_admin_role
from app.db import Database
import logging
import os
from aiogram.types import FSInputFile

router = Router(name=__name__)
logger = logging.getLogger(__name__)


@router.message(Command("start"), StateFilter("*"))
async def start_cmd(
    message: types.Message, state: FSMContext,
    settings: Settings, db: Database
) -> None:
    await state.clear()

    # Foydalanuvchini DBga saqlash
    await db.update_user(
        message.from_user.id,
        message.from_user.full_name,
        message.from_user.username
    )

    has_photo = os.path.exists("image.png")

    if is_admin(settings, message.from_user.id):
        if is_super_admin(settings, message.from_user.id):
            menu = admin_menu()
            text = "Salom, Super Admin! 👋"
        else:
            role = get_admin_role(settings, message.from_user.id)
            role_labels = {
                "dekan":      "Filologiya dekani",
                "ayol_hodim": "Talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’ul",
            }
            label = role_labels.get(role or "", "Xodim")
            menu  = staff_menu(role)
            text  = (
                f"Xush kelibsiz, {label}! 👋\n\n"
                "Siz o'zingizga yo'naltirilgan murojaatlarni qabul qilib, "
                "javob yozishingiz mumkin."
            )

        if has_photo:
            photo = FSInputFile("image.png")
            await message.answer_photo(photo=photo, caption=text, reply_markup=menu)
        else:
            await message.answer(text, reply_markup=menu)

    else:
        caption = (
            "👋 <b>Assalomu aleykum!</b>\n\n"
            "<b>TOSHKENT KIMYO XALQARO UNIVERSITETI NAMANGAN FILIALI\n"
            "Filologiya fakulteti dekanatiga murojaat botiga xush kelibsiz.</b>\n\n"
            "Ushbu bot orqali siz murojaatingizni to'g'ridan-to'g'ri dekan yoki "
            "talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’ulga (ayol-qizlar uchun) yuborishingiz mumkin.\n\n"
            "Kimga murojaat qilmoqchisiz?"
        )
        if has_photo:
            photo = FSInputFile("image.png")
            await message.answer_photo(
                photo=photo, caption=caption,
                parse_mode="HTML", reply_markup=recipient_kb()
            )
        else:
            await message.answer(caption, parse_mode="HTML", reply_markup=recipient_kb())

        await state.set_state(MurojaatStates.recipient)


@router.message(F.text == "🔄 Qayta boshlash", StateFilter("*"))
async def restart_cmd(
    message: types.Message, state: FSMContext,
    settings: Settings, db: Database
) -> None:
    await state.clear()
    await start_cmd(message, state, settings, db)


@router.message(Command("cancel"), StateFilter("*"))
async def cancel_cmd(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    await state.clear()
    if is_admin(settings, message.from_user.id):
        role = get_admin_role(settings, message.from_user.id)
        menu = admin_menu() if is_super_admin(settings, message.from_user.id) else staff_menu(role)
        await message.answer("Bekor qilindi.", reply_markup=menu)
    else:
        await message.answer("Bekor qilindi.", reply_markup=recipient_kb())
        await state.set_state(MurojaatStates.recipient)
