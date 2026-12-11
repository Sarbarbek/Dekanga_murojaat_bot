from __future__ import annotations

import io
import openpyxl
import asyncio
import os
import platform
import re
import zipfile
from typing import List, Optional

from aiogram import F, Router, html, types
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile

from app.time_sync import now_utc5, get_now_utc5_str
from app.config import Settings
from app.db import Database
from app.keyboards import (
    ADMIN_DIRECTORY, admin_activity_pager_kb, admin_answer_kb, admin_answered_kb,
    admin_list_pager_kb, admin_menu, back_kb, broadcast_confirm_kb,
    staff_menu, recipient_kb, users_list_pager_kb
)
from app.states import (
    AdminActivityStates, AdminAnswerStates, AdminDeleteStates,
    AdminSearchStates, AdminBroadcastStates, AdminBackupStates
)
from app.utils import is_admin, get_admin_role, is_super_admin
import logging
import json

logger = logging.getLogger(__name__)

router = Router(name=__name__)

RECIPIENT_LABELS = {
    "dekan":       "👨‍💼 FILOLOGIYA DEKANI",
    "ayol_hodim":  "👩 TALABALARNING IJTIMOIY FAOLLIGINI QO'LLAB-QUVVATLASH BO'YICHA MAS'UL",
    "tolov_cheki": "💳 TO'LOV CHEKI",
}


ROLE_NAMES = {
    "super":      "Super Admin",
    "dekan":      "Filologiya dekani",
    "ayol_hodim": "Ayol hodim (mas'ul)",
}


async def _record_admin_activity(
    db: Database,
    bot: types.Bot,
    settings: Settings,
    user: types.User,
    *,
    action: str,
    target_id: Optional[int] = None,
    details: Optional[str] = None,
    notify_super_admins: bool = False,
) -> None:
    role = get_admin_role(settings, user.id) or "unknown"
    try:
        await db.log_admin_activity(
            admin_id=user.id,
            admin_name=user.full_name,
            username=user.username,
            admin_role=role,
            action=action,
            target_id=target_id,
            details=details,
        )
    except Exception as e:
        logger.error(f"Admin activity log error: {e}")

    logger.info(
        f"ADMIN_ACTIVITY | id={user.id} | role={role} | action={action} | "
        f"target={target_id} | details={details}"
    )

    if notify_super_admins:
        role_label = ROLE_NAMES.get(role, role)
        uname = f" (@{html.quote(user.username)})" if user.username else ""
        details_line = f"\n📝 <b>Tafsilot:</b> {html.quote(details[:400])}" if details else ""
        target_line = f"\n🎯 <b>Murojaat:</b> #{target_id}" if target_id else ""
        notif = (
            f"🕵️ <b>Admin faolligi: {html.quote(action)}</b>\n\n"
            f"👤 <b>Admin:</b> {html.quote(user.full_name)}{uname}\n"
            f"🆔 <b>Telegram ID:</b> <code>{user.id}</code>\n"
            f"🏷 <b>Rol:</b> {html.quote(role_label)}"
            f"{target_line}"
            f"{details_line}"
        )
        for super_id in settings.super_admin_ids:
            if super_id == user.id:
                continue
            try:
                await bot.send_message(super_id, notif, parse_mode="HTML")
            except Exception:
                pass


# ─── /admin buyruği ──────────────────────────────────────────────────────────

@router.message(Command("admin"), StateFilter("*"))
async def admin_cmd(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    if not is_admin(settings, message.from_user.id):
        return
    await state.clear()

    if is_super_admin(settings, message.from_user.id):
        await message.answer("Salom, Super Admin! 👋", reply_markup=admin_menu())
    else:
        role = get_admin_role(settings, message.from_user.id)
        role_labels = {
            "dekan": "Filologiya dekani",
            "ayol_hodim": "Talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’ul"
        }
        label = role_labels.get(role or "", "Xodim")
        await message.answer(
            f"Xush kelibsiz, {label}! 👋\n"
            "Siz o'zingizga yo'naltirilgan murojaatlarni qabul qilib, javob yozishingiz mumkin.",
            reply_markup=staff_menu(role)
        )


# ─── Statistika ──────────────────────────────────────────────────────────────

@router.message(F.text == "📊 Statistika")
async def admin_statistics(
    message: types.Message, settings: Settings, db: Database
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return

    stats = await db.get_statistics()
    text = (
        "📈 *Statistika:*\n\n"
        f"Jami murojaatlar: {stats['total']}\n"
        f"Yangi (javobsiz): {stats['new_count']}\n"
        f"Javob berilganlar: {stats['answered_count']}\n\n"
        "📅 *Bugungi holat:*\n\n"
        f"Bugun kelgan jami: {stats['today_total']}\n"
        f"Bugun kelgan yangi: {stats['today_new']}\n\n"
        "📌 *Bo'yicha:*\n"
        f"└ Dekanga: {stats.get('dekan_total', 0)} (yangi: {stats.get('dekan_new', 0)})\n"
        f"└ Mas'ulga (ayol-qizlar uchun): {stats.get('ayol_total', 0)} (yangi: {stats.get('ayol_new', 0)})"
    )
    await message.answer(text, parse_mode="Markdown")


# ─── Murojaatlar ro'yxati ────────────────────────────────────────────────────

async def _send_murojaatlar_page(
    message: types.Message, db: Database, role: str,
    *, status: str, offset: int
) -> None:
    limit = 10
    rows = await db.list_murojaatlar_by_status(
        status=status, role=role, limit=limit, offset=offset
    )

    menu = admin_menu() if role == "super" else staff_menu(role)

    if not rows:
        await message.answer("Murojaatlar topilmadi.", reply_markup=menu)
        return

    if status == "new":
        await message.answer(
            f"🔴 <b>Yangi (javob berilmagan) murojaatlar</b> ({offset + 1}–{offset + len(rows)}):",
            parse_mode="HTML",
        )
        for appeal_id, user_id, full_name, group_name, created_at, body_text, username, rec_key in rows:
            uname_line = f' | <a href="https://t.me/{username}">@{username}</a>' if username else ""
            rec_label  = RECIPIENT_LABELS.get(rec_key or "dekan", "DEKAN")
            if full_name == "Anonim":
                author_line = (
                    f"🕵️ Anonim [ID: <code>{user_id}</code>]{uname_line}"
                    if role == "super"
                    else "🕵️ Anonim"
                )
            else:
                author_line = f"👤 {html.quote(full_name)} ({html.quote(group_name)}){uname_line}"
            text = (
                f"🔴 <b>#{appeal_id}</b> | {created_at} | {rec_label}\n"
                f"{author_line}\n\n"
                f"{html.quote(body_text or '(MEDIA)')}"
            )
            sent_msg = await message.answer(
                text,
                parse_mode="HTML",
                reply_markup=admin_answer_kb(appeal_id),
            )
            await db.save_admin_message(appeal_id, message.chat.id, sent_msg.message_id)

        if offset > 0 or len(rows) == limit:
            await message.answer(
                "Sahifalar:",
                reply_markup=admin_list_pager_kb(status, offset, limit),
            )
        return

    title = "🟢 Javob berilgan"
    icon  = "🟢"
    lines = [f"{title} murojaatlar:"]
    for appeal_id, user_id, full_name, group_name, created_at, body_text, username, rec_key in rows:
        body_short  = body_text.replace("\n", " ")[:130]
        uname_line  = f' | <a href="https://t.me/{username}">@{username}</a>' if username else ""
        rec_label   = RECIPIENT_LABELS.get(rec_key or "dekan", "DEKAN")
        if full_name == "Anonim":
            author_line = (
                f"🕵️ Anonim [ID: <code>{user_id}</code>]{uname_line}"
                if role == "super"
                else "🕵️ Anonim"
            )
        else:
            author_line = f"{html.quote(full_name)} ({html.quote(group_name)}){uname_line}"
        lines.append(
            f"{icon} #{appeal_id} | {created_at} | {rec_label}\n"
            f"{author_line}\n"
            f"{html.quote(body_short)}"
        )

    await message.answer(
        "\n\n".join(lines),
        reply_markup=admin_list_pager_kb(status, offset, limit),
        parse_mode="HTML"
    )


@router.message(F.text == "🗂 Murojaatlar (Yangi)")
async def admin_list_new(
    message: types.Message, settings: Settings, db: Database
) -> None:
    role = get_admin_role(settings, message.from_user.id)
    if role is None:
        return
    await _send_murojaatlar_page(message, db, role, status="new", offset=0)


@router.message(F.text == "✅ Murojaatlar (Javob berilgan)")
async def admin_list_answered(
    message: types.Message, settings: Settings, db: Database
) -> None:
    role = get_admin_role(settings, message.from_user.id)
    if role is None:
        return
    await _send_murojaatlar_page(message, db, role, status="answered", offset=0)


@router.callback_query(F.data.startswith("list:"))
async def admin_list_pager(
    call: types.CallbackQuery, settings: Settings, db: Database
) -> None:
    role = get_admin_role(settings, call.from_user.id)
    if role is None:
        await call.answer("Ruxsat yo'q", show_alert=True)
        return

    try:
        _, status, offset_raw = call.data.split(":", 2)
        offset = max(0, int(offset_raw))
    except Exception:
        await call.answer("Xato", show_alert=True)
        return

    msg = call.message
    if msg is None:
        await call.answer()
        return

    limit = 10
    rows = await db.list_murojaatlar_by_status(
        status=status, role=role, limit=limit, offset=offset
    )
    if not rows:
        await call.answer("Murojaatlar topilmadi", show_alert=True)
        return

    if status == "new":
        await msg.answer(
            f"🔴 <b>Yangi (javob berilmagan) murojaatlar</b> ({offset + 1}–{offset + len(rows)}):",
            parse_mode="HTML",
        )
        for appeal_id, user_id, full_name, group_name, created_at, body_text, username, rec_key in rows:
            uname_line = f' | <a href="https://t.me/{username}">@{username}</a>' if username else ""
            rec_label  = RECIPIENT_LABELS.get(rec_key or "dekan", "DEKAN")
            if full_name == "Anonim":
                author_line = (
                    f"🕵️ Anonim [ID: <code>{user_id}</code>]{uname_line}"
                    if role == "super"
                    else "🕵️ Anonim"
                )
            else:
                author_line = f"👤 {html.quote(full_name)} ({html.quote(group_name)}){uname_line}"
            sent_msg = await msg.answer(
                f"🔴 <b>#{appeal_id}</b> | {created_at} | {rec_label}\n"
                f"{author_line}\n\n"
                f"{html.quote(body_text or '(MEDIA)')}",
                parse_mode="HTML",
                reply_markup=admin_answer_kb(appeal_id),
            )
            await db.save_admin_message(appeal_id, msg.chat.id, sent_msg.message_id)
        await msg.answer(
            "Sahifalar:",
            reply_markup=admin_list_pager_kb(status, offset, limit),
        )
        await call.answer()
        return

    title = "Javob berilgan"
    lines = [f"{title} murojaatlar:"]
    for appeal_id, user_id, full_name, group_name, created_at, body_text, username, rec_key in rows:
        body_short = body_text.replace("\n", " ")[:130]
        uname_line = f' | <a href="https://t.me/{username}">@{username}</a>' if username else ""
        rec_label  = RECIPIENT_LABELS.get(rec_key or "dekan", "DEKAN")
        if full_name == "Anonim":
            author_line = (
                f"🕵️ Anonim [ID: <code>{user_id}</code>]{uname_line}"
                if role == "super"
                else "🕵️ Anonim"
            )
        else:
            author_line = f"{html.quote(full_name)} ({html.quote(group_name)}){uname_line}"
        lines.append(
            f"#{appeal_id} | {created_at} | {rec_label}\n"
            f"{author_line}\n"
            f"{html.quote(body_short)}"
        )

    await msg.edit_text(
        "\n\n".join(lines),
        reply_markup=admin_list_pager_kb(status, offset, limit),
        parse_mode="HTML"
    )
    await call.answer()


# ─── Excel eksport ───────────────────────────────────────────────────────────

async def _send_excel(
    message: types.Message, db: Database, role: str, *, status: str
) -> None:
    wait_msg = await message.answer("📊 Fayl tayyorlanmoqda, kuting...")

    rows = await db.export_murojaatlar(status=status, role=role)
    total_count = len(rows)

    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Murojaatlar"

    headers = [
        "№", "ID", "User ID", "Username", "F.I.SH", "Pasport", "Tel",
        "Guruh", "Kimga", "Murojaat vaqti", "Javob vaqti",
        "Status", "Murojaat matni", "Berilgan javob"
    ]
    ws.append(headers)
    bold_font = Font(bold=True)
    for cell in ws[1]:
        cell.font = bold_font

    rec_map = {
        "dekan":       "Filologiya dekani",
        "ayol_hodim":  "Talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’ul (ayol-qizlar uchun)",
        "tolov_cheki": "To'lov cheki",
    }
    status_map = {
        "answered": "Javob berilgan",
        "new":      "Javob berilmagan",
    }

    for idx, r in enumerate(rows, start=1):
        # r: (id, user_id, username, full_name, passport, phone, group_name,
        #      recipient_key, created_at, answered_at, status, body_text, answer_text)
        data = list(r)
        if data[3] == "Anonim" and role != "super":
            data[1] = "Anonim"
            data[2] = "Anonim"
        data[7]  = rec_map.get(data[7], data[7])    # recipient_key → label
        data[10] = status_map.get(data[10], data[10])  # status → o'zbek
        if data[6]:
            data[6] = str(data[6]).upper()
        ws.append([idx] + data)

    for col_cells in ws.columns:
        length = max(len(str(cell.value or "")) for cell in col_cells)
        ws.column_dimensions[col_cells[0].column_letter].width = min(length + 2, 50)

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)

    file = types.BufferedInputFile(
        bio.getvalue(),
        filename=f"murojaatlar_{role}_{status}.xlsx"
    )
    await message.answer_document(
        file, caption=f"✅ Jami: {total_count} ta murojaat"
    )
    try:
        await wait_msg.delete()
    except Exception:
        pass


@router.message(F.text == "📥 Umumiy holatni yuklab olish")
async def admin_export_all(
    message: types.Message, settings: Settings, db: Database, bot: types.Bot
) -> None:
    role = get_admin_role(settings, message.from_user.id)
    if role is None:
        return
    await _record_admin_activity(
        db, bot, settings, message.from_user,
        action="Excel yukladi",
        details=f"rol={role}",
        notify_super_admins=(role != "super"),
    )
    await _send_excel(message, db, role, status="all")


def _safe_filename(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-]+", "_", (text or "").strip())
    return cleaned.strip("_") or "fayl"


@router.message(F.text == "💳 To'lov cheklari hisoboti")
async def admin_tolov_cheklari_report(
    message: types.Message, settings: Settings, db: Database, bot: types.Bot
) -> None:
    role = get_admin_role(settings, message.from_user.id)
    if role not in ("dekan", "super"):
        return

    rows = await db.export_tolov_cheklari()
    if not rows:
        await message.answer("Hozircha to'lov cheklari mavjud emas.")
        return

    wait_msg = await message.answer("💳 To'lov cheklari hisoboti va medialar tayyorlanmoqda, kuting...")
    try:
        from openpyxl.styles import Font
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Tolov_cheklari"

        headers = [
            "№", "ID", "User ID", "Username", "F.I.SH", "Pasport / JSHSHIR", "Guruh",
            "Yuborilgan vaqt", "Javob vaqti", "Status", "Izoh", "Javob", "Media turi"
        ]
        ws.append(headers)
        bold_font = Font(bold=True)
        for cell in ws[1]:
            cell.font = bold_font

        status_map = {
            "answered": "Javob berilgan",
            "new":      "Ko'rilmagan",
        }
        for idx, r in enumerate(rows, start=1):
            # r: (id, user_id, username, full_name, passport, group_name, created_at, answered_at, status, body_text, answer_text, file_id, file_type)
            ws.append([
                idx,
                r[0],
                r[1],
                r[2],
                r[3],
                r[4],
                str(r[5] or "").upper(),
                r[6],
                r[7],
                status_map.get(r[8], r[8]),
                r[9],
                r[10],
                r[12],
            ])

        for col_cells in ws.columns:
            length = max(len(str(cell.value or "")) for cell in col_cells)
            ws.column_dimensions[col_cells[0].column_letter].width = min(length + 2, 50)

        excel_bio = io.BytesIO()
        wb.save(excel_bio)
        excel_bio.seek(0)

        await message.answer_document(
            types.BufferedInputFile(excel_bio.getvalue(), filename="tolov_cheklari_hisoboti.xlsx"),
            caption=f"📊 To'lov cheklari Excel hisoboti (Jami: {len(rows)} ta)"
        )

        # Barcha medialarni ZIP arxivga yig'ish (avval DB dan, bo'lmasa Telegram dan)
        max_zip_bytes = 45 * 1024 * 1024
        part_num = 1
        zip_bio = io.BytesIO()
        zf = zipfile.ZipFile(zip_bio, "w", compression=zipfile.ZIP_DEFLATED)
        files_in_zip = 0
        total_media = 0

        for idx, r in enumerate(rows, start=1):
            appeal_id, _, _, full_name, _, group_name, _, _, _, _, _, file_id, file_type = r
            if not file_id:
                continue
            try:
                file_bytes = None
                ext = ".jpg" if file_type == "photo" else ".bin"
                db_file = await db.get_chek_file(appeal_id)
                if db_file is not None:
                    saved_name, file_bytes = db_file
                    ext = os.path.splitext(saved_name)[1] or ext
                else:
                    tg_file = await bot.get_file(file_id)
                    if not tg_file.file_path:
                        continue
                    downloaded = await bot.download_file(tg_file.file_path)
                    file_bytes = downloaded.read()
                    ext = os.path.splitext(tg_file.file_path)[1] or ext

                arc_name = f"{idx}_{appeal_id}_{_safe_filename(group_name)}_{_safe_filename(full_name)}{ext}"

                if files_in_zip > 0 and (zip_bio.tell() + len(file_bytes)) > max_zip_bytes:
                    zf.close()
                    zip_bio.seek(0)
                    await message.answer_document(
                        types.BufferedInputFile(zip_bio.getvalue(), filename=f"tolov_cheklari_media_{part_num}.zip"),
                        caption=f"📦 To'lov cheklari medialari ({part_num}-qism, {files_in_zip} ta fayl)"
                    )
                    part_num += 1
                    zip_bio = io.BytesIO()
                    zf = zipfile.ZipFile(zip_bio, "w", compression=zipfile.ZIP_DEFLATED)
                    files_in_zip = 0

                zf.writestr(arc_name, file_bytes)
                files_in_zip += 1
                total_media += 1
            except Exception as e:
                logger.warning(f"Chek mediasini yuklashda xato (#{appeal_id}): {e}")

        zf.close()
        if files_in_zip > 0:
            zip_bio.seek(0)
            suffix = f"_{part_num}" if part_num > 1 else ""
            await message.answer_document(
                types.BufferedInputFile(zip_bio.getvalue(), filename=f"tolov_cheklari_media{suffix}.zip"),
                caption=f"📦 Barcha to'lov cheklari medialari (Jami: {total_media} ta fayl)"
            )
    finally:
        try:
            await wait_msg.delete()
        except Exception:
            pass


# ─── Qidiruv ─────────────────────────────────────────────────────────────────

@router.message(F.text == "🔍 Qidiruv")
async def admin_start_search(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return
    await state.clear()
    await message.answer(
        "Qidiruv uchun matn kiriting (ism, guruh yoki murojaat matnidan):"
    )
    await state.set_state(AdminSearchStates.waiting_query)


@router.message(AdminSearchStates.waiting_query)
async def admin_process_search(
    message: types.Message, state: FSMContext,
    settings: Settings, db: Database, bot: types.Bot
) -> None:
    role = get_admin_role(settings, message.from_user.id)
    if role is None:
        await state.clear()
        return

    query = (message.text or "").strip()
    if not query:
        await message.answer("Iltimos, qidiruv matnini yuboring.")
        return

    await _record_admin_activity(
        db, bot, settings, message.from_user,
        action="Qidiruv",
        details=query[:200],
    )

    rows = await db.search_murojaatlar(query=query, limit=10)

    if not rows:
        await message.answer("Hech qanday natija topilmadi.", reply_markup=admin_menu())
        await state.clear()
        return

    lines = [f"🔍 *'{query}' bo'yicha natijalar:*"]
    for appeal_id, user_id, full_name, group_name, created_at, mstatus, body_text, rec_key in rows:
        body_short  = body_text.replace("\n", " ")[:130]
        status_icon = "🔴 Yangi" if mstatus == "new" else "🟢 Javob berilgan"
        rec_label   = RECIPIENT_LABELS.get(rec_key or "dekan", "DEKAN")
        lines.append(
            f"{status_icon}\n"
            f"#{appeal_id} | {created_at} | {rec_label}\n"
            f"{full_name} ({group_name}) | uid={user_id}\n"
            f"{body_short}"
        )

    await message.answer("\n\n".join(lines), parse_mode="Markdown", reply_markup=admin_menu())
    await state.clear()


# ─── Javob berish ────────────────────────────────────────────────────────────

@router.callback_query(F.data == "answered_noop")
async def answered_noop_cb(call: types.CallbackQuery) -> None:
    await call.answer("Ushbu murojaatga allaqachon javob berilgan ✅", show_alert=True)


@router.callback_query(F.data.startswith("answer:"))
async def answer_start(
    call: types.CallbackQuery, state: FSMContext, settings: Settings, db: Database
) -> None:
    role = get_admin_role(settings, call.from_user.id)
    if role is None:
        await call.answer("Ruxsat yo'q", show_alert=True)
        return

    _, appeal_id_raw = call.data.split(":", 1)
    try:
        appeal_id = int(appeal_id_raw)
    except ValueError:
        await call.answer("Xato", show_alert=True)
        return

    info = await db.get_murojaat_info(appeal_id)
    if info and info.get("status") != "new":
        try:
            await call.message.edit_reply_markup(reply_markup=admin_answered_kb())
        except Exception:
            pass
        await call.answer("⚠️ Ushbu murojaatga allaqachon javob berilgan.", show_alert=True)
        return

    await state.clear()
    await state.update_data(
        appeal_id=appeal_id,
        source_chat_id=call.message.chat.id if call.message else None,
        source_message_id=call.message.message_id if call.message else None,
    )
    await state.set_state(AdminAnswerStates.waiting_answer)
    await call.message.answer(f"#{appeal_id} murojaat uchun javobingizni yozing:")
    await call.answer()


@router.message(AdminAnswerStates.waiting_answer)
async def answer_finish(
    message: types.Message, state: FSMContext,
    settings: Settings, db: Database, bot: types.Bot
) -> None:
    if not is_admin(settings, message.from_user.id):
        await message.answer("Ruxsat yo'q")
        await state.clear()
        return

    data = await state.get_data()
    appeal_id = int(data.get("appeal_id"))
    owner_id  = await db.get_murojaat_owner(appeal_id)

    if owner_id is None:
        await message.answer("Murojaat topilmadi.")
        await state.clear()
        return

    answer_text = (message.text or "").strip()
    if not answer_text:
        await message.answer("Javob matnini yuboring.")
        return

    is_success = await db.set_answer(
        appeal_id=appeal_id, answer_text=answer_text,
        answered_by=message.from_user.id
    )
    if not is_success:
        await message.answer("⚠️ Ushbu murojaatga allaqachon javob berilgan.")
        await state.clear()
        return

    # Barcha adminlardagi murojaat xabari tagidagi tugmani '(Javob berilgan)' ga o'zgartirish
    admin_msgs = set(await db.get_admin_messages(appeal_id))
    src_chat = data.get("source_chat_id")
    src_msg = data.get("source_message_id")
    if src_chat and src_msg:
        admin_msgs.add((int(src_chat), int(src_msg)))

    for chat_id, msg_id in admin_msgs:
        try:
            await bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=msg_id,
                reply_markup=admin_answered_kb(),
            )
        except Exception:
            pass

    # Murojaat kiminiga qarab sarlavha
    info = await db.get_murojaat_info(appeal_id)
    rec_key = (info or {}).get("recipient_key", "dekan")
    if rec_key == "ayol_hodim":
        title = "Talabalarni ijtimoiy faolligini qo’llab-quvvatlash bo’yicha mas’uldan javob"
    elif rec_key == "tolov_cheki":
        title = "To'lov cheki bo'yicha javob"
    else:
        title = "Filologiya dekani tomonidan javob"

    try:
        await bot.send_message(
            owner_id,
            f"🔔 <b>{title}</b>\n\n{answer_text}\n\n"
            "<i>Yangi murojaat uchun /start ni bosing.</i>",
            parse_mode="HTML",
            reply_markup=recipient_kb()
        )
        await message.answer("Javob foydalanuvchiga yuborildi ✅")
        await _record_admin_activity(
            db, bot, settings, message.from_user,
            action="Javob berildi",
            target_id=appeal_id,
            details=f"Talaba ID: {owner_id} | Javob: {answer_text[:250]}",
            notify_super_admins=True,
        )
    except Exception:
        await message.answer("Xatolik: foydalanuvchi botni bloklagan bo'lishi mumkin.")

    await state.clear()


# ─── Broadcast ───────────────────────────────────────────────────────────────

@router.message(F.text == "📢 Xabar yuborish")
async def admin_broadcast_start(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return
    await message.answer(
        "Barcha foydalanuvchilarga yuboriladigan xabarni kiriting\n"
        "(bekor qilish uchun /cancel):"
    )
    await state.set_state(AdminBroadcastStates.waiting_message)


@router.message(AdminBroadcastStates.waiting_message)
async def admin_broadcast_confirm(
    message: types.Message, state: FSMContext
) -> None:
    await state.update_data(broadcast_msg=message.text)
    await message.answer(
        f"Ushbu xabarni barcha foydalanuvchilarga yuborasizmi?\n\n{message.text}",
        reply_markup=broadcast_confirm_kb()
    )
    await state.set_state(AdminBroadcastStates.confirm_broadcast)


@router.callback_query(AdminBroadcastStates.confirm_broadcast, F.data.startswith("broadcast:"))
async def admin_broadcast_finish(
    call: types.CallbackQuery, state: FSMContext,
    db: Database, bot: types.Bot
) -> None:
    action = call.data.split(":")[1]
    if action == "cancel":
        await call.message.edit_text("Bekor qilindi.")
        await state.clear()
        return

    data = await state.get_data()
    msg_text  = str(data.get("broadcast_msg"))
    user_ids: List[int] = await db.get_all_user_ids()

    await call.message.edit_text(f"🚀 Yuborilmoqda... (Jami: {len(user_ids)})")

    success_count = 0
    fail_count    = 0
    for uid in user_ids:
        try:
            await bot.send_message(uid, msg_text)
            success_count += 1
        except Exception:
            fail_count += 1
        await asyncio.sleep(0.034)

    logger.info(f"Broadcast — Yetkazildi: {success_count}, Xatolik: {fail_count}")
    await call.message.answer(
        f"✅ Yakunlandi.\n\nYetkazildi: {success_count}\nXatolik: {fail_count}"
    )
    await state.clear()


# ─── Bot holati ──────────────────────────────────────────────────────────────

@router.message(F.text == "⚙️ Bot holati")
async def admin_bot_status(message: types.Message, settings: Settings) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return

    now      = get_now_utc5_str()
    os_info  = f"{platform.system()} {platform.release()}"
    log_size = "Noma'lum"
    if os.path.exists("logs/bot.log"):
        size_bytes = os.path.getsize("logs/bot.log")
        log_size   = f"{size_bytes / 1024:.2f} KB"

    text = (
        "⚙️ **Bot tizim holati:**\n\n"
        f"⏰ **Vaqt:** {now}\n"
        f"🖥 **OS:** {os_info}\n"
        f"🐍 **Python:** {platform.python_version()}\n"
        f"📁 **Log hajmi:** {log_size}\n"
        f"✅ **Holat:** Ishlamoqda"
    )
    await message.answer(text, parse_mode="Markdown")


# ─── Loglarni yuklash ────────────────────────────────────────────────────────

@router.message(F.text == "📋 Loglarni yuklash")
async def admin_download_logs(message: types.Message, settings: Settings) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return

    log_path = "logs/bot.log"
    if os.path.exists(log_path):
        file = FSInputFile(
            log_path,
            filename=f"bot_log_{now_utc5().strftime('%d_%m_%H%M')}.log"
        )
        await message.answer_document(file, caption="📄 Bot jurnallari (logs)")
    else:
        await message.answer("❌ Log fayli topilmadi.")


# ─── Foydalanuvchilar ────────────────────────────────────────────────────────

@router.message(F.text == "👥 Foydalanuvchilar")
async def admin_users_list_handler(
    message: types.Message, settings: Settings, db: Database
) -> None:
    role = get_admin_role(settings, message.from_user.id)
    if role is None:
        return
    await _send_users_page(message.chat.id, message.bot, db, 0, role=role)


@router.callback_query(F.data.startswith("users_list:"))
async def admin_users_list_callback(
    call: types.CallbackQuery, settings: Settings, db: Database
) -> None:
    role = get_admin_role(settings, call.from_user.id)
    if role is None:
        await call.answer("Bunga ruxsatingiz yo'q!", show_alert=True)
        return

    offset = int(call.data.split(":")[1])
    try:
        await _send_users_page(
            call.message.chat.id, call.bot, db, offset, call.message.message_id, role=role  # type: ignore
        )
    except Exception as e:
        logger.error(f"users_list pagination error: {e}")
    await call.answer()


async def _send_users_page(
    chat_id: int, bot: types.Bot, db: Database,
    offset: int, message_id: int = None, role: Optional[str] = None
) -> None:
    limit = 20
    users, total_count, phone_count = await db.get_users_list(offset, limit, role=role)

    text = f"👥 Foydalanuvchilar (Jami: {total_count} | 📱 {phone_count}):\n\n"
    for i, u in enumerate(users, start=offset + 1):
        has_phone    = bool(u.get("phone"))
        icon         = "✅" if has_phone else "⚠️"
        name_display = u['full_name'] or "Noma'lum"
        if u.get('username'):
            name_display += f" (@{u['username']})"
        phone_display = u['phone'] if has_phone else "[Raqamsiz]"
        try:
            date_str = u['created_at'].strftime("%d.%m.%y %H:%M")
        except Exception:
            date_str = str(u['created_at'])[:16]
        text += (
            f"{i}. {icon} {name_display} ({u['user_id']}) "
            f"— {phone_display} — [{date_str}]\n"
        )

    if not users:
        text += "Foydalanuvchilar topilmadi.\n"

    kb = users_list_pager_kb(offset, limit, total_count)
    if message_id:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, reply_markup=kb)
    else:
        await bot.send_message(chat_id, text, reply_markup=kb)


# ─── Backup & Restore ────────────────────────────────────────────────────────

@router.message(F.text == "💾 Zahira nusxa (Backup)")
async def admin_backup_start(
    message: types.Message, settings: Settings, db: Database
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return

    wait_msg = await message.answer("💾 Zahiralanmoqda, kuting...")
    try:
        backup_data = await db.get_full_backup()
        json_str    = json.dumps(backup_data, indent=2, ensure_ascii=False)
        bio = io.BytesIO(json_str.encode('utf-8'))
        bio.seek(0)
        filename = f"backup_{now_utc5().strftime('%Y%m%d_%H%M%S')}.json"
        file = types.BufferedInputFile(bio.getvalue(), filename=filename)
        await message.answer_document(
            file,
            caption=(
                f"✅ Zahira nusxa tayyor!\n\n"
                f"👥 Foydalanuvchilar: {len(backup_data['users'])}\n"
                f"📝 Murojaatlar: {len(backup_data['murojaatlar'])}"
            )
        )
        logger.info(f"Admin {message.from_user.id} zahira oldi.")
    except Exception as e:
        logger.error(f"Backup error: {e}")
        await message.answer("⚠️ Zahira nusxa olishda xatolik yuz berdi.")
    finally:
        await wait_msg.delete()


@router.message(F.text == "📥 Ma'lumotni tiklash (Restore)")
async def admin_restore_start(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return

    await message.answer(
        "📥 Tiklash uchun `.json` zahira faylini yuboring.\n\n"
        "⚠️ *DIQQAT:* Bu amal mavjud ma'lumotlarni yangilashi mumkin!",
        parse_mode="Markdown"
    )
    await state.set_state(AdminBackupStates.waiting_restore_file)


@router.message(AdminBackupStates.waiting_restore_file, F.document)
async def admin_restore_process(
    message: types.Message, state: FSMContext,
    db: Database, bot: types.Bot, settings: Settings
) -> None:
    if not is_super_admin(settings, message.from_user.id) or not message.document:
        return
    if not (message.document.file_name or "").endswith(".json"):
        await message.answer("❌ Faqat `.json` formatidagi zahira faylini yuboring.")
        return

    wait_msg = await message.answer("⏳ Fayl yuklanmoqda...")
    try:
        file      = await bot.get_file(message.document.file_id)
        content   = await bot.download_file(file.file_path)
        data      = json.loads(content.read().decode('utf-8'))
        result    = await db.restore_full_backup(data)
        await message.answer(
            f"✅ Ma'lumotlar tiklandi!\n\n"
            f"👥 Foydalanuvchilar: {result['users']}\n"
            f"📝 Murojaatlar: {result['murojaatlar']}",
            reply_markup=admin_menu()
        )
        logger.info(f"Admin {message.from_user.id} restore qildi.")
    except Exception as e:
        logger.error(f"Restore error: {e}")
        await message.answer("⚠️ Tiklashda xatolik. Fayl formati noto'g'ri bo'lishi mumkin.")
    finally:
        await state.clear()
        await wait_msg.delete()


# ─── Admin faolligi (Super Admin audit) ──────────────────────────────────────

def _format_activity_lines(rows: List[dict], admin_id: Optional[int] = None) -> str:
    if admin_id is not None:
        known = ADMIN_DIRECTORY.get(admin_id)
        label = f"{html.quote(known)} (<code>{admin_id}</code>)" if known else f"ID: <code>{admin_id}</code>"
        header = f"🕵️ <b>Admin faolligi — {label}:</b>"
    else:
        header = "🕵️ <b>Oxirgi admin faolliklari:</b>"
    parts = [header]
    for r in rows:
        role_label = ROLE_NAMES.get(r.get("admin_role") or "", r.get("admin_role") or "")
        uname = f" (@{html.quote(r['username'])})" if r.get("username") else ""
        target = f" | Murojaat #{r['target_id']}" if r.get("target_id") else ""
        details = f"\n└ {html.quote(r['details'][:150])}" if r.get("details") else ""
        dir_name = ADMIN_DIRECTORY.get(r["admin_id"])
        display_name = r.get("admin_name") or dir_name or "Noma'lum"
        if dir_name and dir_name.lower() not in display_name.lower():
            display_name = f"{dir_name} / {display_name}"
        parts.append(
            f"• <b>{html.quote(r['action'])}</b>{target} — <i>{r['created_at']}</i>\n"
            f"  👤 {html.quote(display_name)}{uname}\n"
            f"  🆔 <code>{r['admin_id']}</code> | {html.quote(role_label)}"
            f"{details}"
        )
    return "\n\n".join(parts)


@router.message(F.text == "🕵️ Admin faolligi")
async def admin_activity_list(
    message: types.Message, settings: Settings, db: Database
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return

    limit = 8
    rows = await db.list_admin_activities(limit=limit, offset=0)
    if not rows:
        await message.answer(
            "🕵️ Hozircha admin faolligi yozuvlari yo'q.\n"
            "Quyidan kerakli adminni tanlashingiz mumkin:",
            reply_markup=admin_activity_pager_kb(None, 0, limit),
        )
        return

    await message.answer(
        _format_activity_lines(rows),
        parse_mode="HTML",
        reply_markup=admin_activity_pager_kb(None, 0, limit),
    )


@router.callback_query(F.data.startswith("act:"))
async def admin_activity_pager(
    call: types.CallbackQuery, settings: Settings, db: Database
) -> None:
    if not is_super_admin(settings, call.from_user.id):
        await call.answer("Ruxsat yo'q", show_alert=True)
        return

    try:
        _, filter_raw, offset_raw = call.data.split(":", 2)
        filter_id = int(filter_raw)
        admin_id = filter_id if filter_id != 0 else None
        offset = max(0, int(offset_raw))
    except Exception:
        await call.answer("Xato", show_alert=True)
        return

    limit = 8
    rows = await db.list_admin_activities(admin_id=admin_id, limit=limit, offset=offset)
    if not rows:
        if offset > 0:
            await call.answer("Boshqa yozuvlar topilmadi", show_alert=True)
            return
        if call.message:
            if admin_id is not None:
                known = ADMIN_DIRECTORY.get(admin_id)
                label = f"<b>{html.quote(known)}</b> (<code>{admin_id}</code>)" if known else f"<code>{admin_id}</code>"
                empty_text = f"🕵️ {label} bo'yicha hozircha faollik yozuvlari yo'q."
            else:
                empty_text = "🕵️ Hozircha admin faolligi yozuvlari yo'q."
            try:
                await call.message.edit_text(
                    empty_text,
                    parse_mode="HTML",
                    reply_markup=admin_activity_pager_kb(admin_id, 0, limit),
                )
            except Exception:
                pass
        await call.answer()
        return

    if call.message:
        try:
            await call.message.edit_text(
                _format_activity_lines(rows, admin_id=admin_id),
                parse_mode="HTML",
                reply_markup=admin_activity_pager_kb(admin_id, offset, limit),
            )
        except Exception:
            pass
    await call.answer()


@router.callback_query(F.data == "act_search")
async def admin_activity_search_start(
    call: types.CallbackQuery, state: FSMContext, settings: Settings
) -> None:
    if not is_super_admin(settings, call.from_user.id):
        await call.answer("Ruxsat yo'q", show_alert=True)
        return

    await state.set_state(AdminActivityStates.waiting_admin_id)
    if call.message:
        await call.message.answer(
            "🔍 Tekshirmoqchi bo'lgan admin (Dekan yoki Ayol hodim) ning "
            "<b>Telegram ID</b> raqamini kiriting:\n"
            "(masalan: <code>6369780293</code>)",
            parse_mode="HTML",
        )
    await call.answer()


@router.message(AdminActivityStates.waiting_admin_id)
async def admin_activity_search_process(
    message: types.Message, state: FSMContext, settings: Settings, db: Database
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        await state.clear()
        return

    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("⚠️ Iltimos, faqat raqamlardan iborat Telegram ID kiriting:")
        return

    target_admin_id = int(raw)
    await state.clear()

    limit = 8
    rows = await db.list_admin_activities(admin_id=target_admin_id, limit=limit, offset=0)
    if not rows:
        await message.answer(
            f"🕵️ Telegram ID <code>{target_admin_id}</code> bo'yicha faollik topilmadi.",
            parse_mode="HTML",
            reply_markup=admin_menu(),
        )
        return

    await message.answer(
        _format_activity_lines(rows, admin_id=target_admin_id),
        parse_mode="HTML",
        reply_markup=admin_activity_pager_kb(target_admin_id, 0, limit),
    )


# ─── Murojaat / chekni o'chirish (DB + barcha dekanlar chatidan) ─────────────

def _parse_delete_ids(raw: str) -> List[int]:
    ids: List[int] = []
    for part in re.split(r"[\s,;]+", raw.strip()):
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            if bounds[0].isdigit() and bounds[1].isdigit():
                start, end = int(bounds[0]), int(bounds[1])
                if start <= end and (end - start) <= 200:
                    ids.extend(range(start, end + 1))
        elif part.isdigit():
            ids.append(int(part))
    return list(dict.fromkeys(ids))


async def _delete_appeals_everywhere(
    db: Database, bot: types.Bot, ids: List[int]
) -> tuple[int, int]:
    deleted_db = 0
    deleted_tg = 0
    for appeal_id in ids:
        admin_msgs = await db.get_admin_messages(appeal_id)
        for chat_id, msg_id in admin_msgs:
            try:
                await bot.delete_message(chat_id=chat_id, message_id=msg_id)
                deleted_tg += 1
            except Exception:
                pass
        if await db.delete_murojaat(appeal_id):
            deleted_db += 1
    if deleted_db > 0:
        await db.resequence_murojaatlar()
    return deleted_db, deleted_tg


@router.message(Command("reseq"), StateFilter("*"))
async def admin_resequence_cmd(
    message: types.Message, settings: Settings, db: Database
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return
    total = await db.resequence_murojaatlar()
    await message.answer(
        f"✅ Murojaatlar ID raqamlari 1 dan {total} gacha uzluksiz tartiblandi.",
        reply_markup=admin_menu(),
    )


@router.message(Command("del"), StateFilter("*"))
async def admin_delete_cmd(
    message: types.Message, settings: Settings, db: Database, bot: types.Bot
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Foydalanish: `/del 45` yoki `/del 40-45`", parse_mode="Markdown")
        return
    ids = _parse_delete_ids(parts[1])
    if not ids:
        await message.answer("⚠️ ID raqamlari noto'g'ri.")
        return
    deleted_db, deleted_tg = await _delete_appeals_everywhere(db, bot, ids)
    await message.answer(
        f"🗑 O'chirildi:\n"
        f"• Bazadan: {deleted_db} ta\n"
        f"• Dekan/admin chatlaridan: {deleted_tg} ta xabar",
        reply_markup=admin_menu(),
    )


@router.message(F.text == "🗑 Murojaat o'chirish")
async def admin_delete_start(
    message: types.Message, state: FSMContext, settings: Settings
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        return
    await state.set_state(AdminDeleteStates.waiting_ids)
    await message.answer(
        "🗑 O'chirmoqchi bo'lgan murojaat yoki chek **ID raqam(lar)ini** kiriting\n"
        "(masalan: `15` yoki `15, 16, 17` yoki `10-15`):\n\n"
        "❗️ Bu amal murojaatni ham bazadan, ham dekanlar chatidan o'chiradi.",
        parse_mode="Markdown",
        reply_markup=back_kb(),
    )


@router.message(AdminDeleteStates.waiting_ids)
async def admin_delete_process(
    message: types.Message, state: FSMContext,
    settings: Settings, db: Database, bot: types.Bot
) -> None:
    if not is_super_admin(settings, message.from_user.id):
        await state.clear()
        return
    if message.text in ("⬅️ Ortga", "🔄 Qayta boshlash"):
        await state.clear()
        await message.answer("Bekor qilindi.", reply_markup=admin_menu())
        return

    ids = _parse_delete_ids(message.text or "")
    if not ids:
        await message.answer("⚠️ Iltimos, to'g'ri ID raqamini kiriting (masalan: 15 yoki 10-15):")
        return

    deleted_db, deleted_tg = await _delete_appeals_everywhere(db, bot, ids)
    await state.clear()
    await message.answer(
        f"🗑 O'chirildi:\n"
        f"• Bazadan: {deleted_db} ta\n"
        f"• Dekan/admin chatlaridan: {deleted_tg} ta xabar",
        reply_markup=admin_menu(),
    )
