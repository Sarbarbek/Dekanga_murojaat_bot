import asyncio
import logging
import os
import sys

logger = logging.getLogger(__name__)


async def _run_cmd(*args: str) -> tuple[int, str, str]:
    """Buyruqni asinxron tarzda ishga tushirish."""
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    return (
        proc.returncode or 0,
        stdout.decode("utf-8", errors="replace").strip(),
        stderr.decode("utf-8", errors="replace").strip(),
    )


async def auto_update_task(
    dp,
    bot=None,
    admin_ids: list[int] | None = None,
    interval_seconds: int = 60,
) -> bool:
    """
    Har `interval_seconds` soniyada GitHub (origin/main) ni tekshiradi.
    Agar yangi commit bo'lsa, kodni yangilab pollingni to'xtatadi
    (NSSM servisi esa jarayonni avtomatik qayta ishga tushiradi).
    """
    if os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_PROJECT_ID"):
        logger.info("Railway muhiti aniqlandi — ichki auto-update o'chirildi (Railway o'zi deploy qiladi).")
        return False

    enabled = os.getenv("AUTO_UPDATE", "true").strip().lower()
    if enabled in ("0", "false", "no", "off"):
        logger.info("Avtomatik yangilanish (AUTO_UPDATE) o'chirilgan.")
        return False

    if not os.path.isdir(".git"):
        logger.info(".git papkasi topilmadi — avtomatik yangilanish ishlamaydi.")
        return False

    logger.info(f"Avtomatik yangilanish kuzatuvi yoqildi (har {interval_seconds} soniyada).")

    while True:
        await asyncio.sleep(interval_seconds)
        try:
            code, _, err = await _run_cmd("git", "fetch", "origin", "main")
            if code != 0:
                logger.debug(f"git fetch xatoligi: {err}")
                continue

            _, local_hash, _ = await _run_cmd("git", "rev-parse", "HEAD")
            _, remote_hash, _ = await _run_cmd("git", "rev-parse", "origin/main")

            if not local_hash or not remote_hash or local_hash == remote_hash:
                continue

            logger.info(
                f"Yangi yangilanish topildi! ({local_hash[:7]} -> {remote_hash[:7]}). Yuklab olinmoqda..."
            )

            _, changed_files, _ = await _run_cmd(
                "git", "diff", "--name-only", local_hash, remote_hash
            )

            code, out, err = await _run_cmd("git", "pull", "--ff-only", "origin", "main")
            if code != 0:
                logger.warning(f"git pull --ff-only xato berdi ({err}), reset --hard qilinmoqda...")
                code, out, err = await _run_cmd("git", "reset", "--hard", "origin/main")
                if code != 0:
                    logger.error(f"Yangilanishni qo'llashda xatolik: {err}")
                    continue

            if "requirements.txt" in changed_files:
                logger.info("requirements.txt o'zgargan — paketlar yangilanmoqda...")
                await _run_cmd(
                    sys.executable, "-m", "pip", "install", "-r", "requirements.txt", "--quiet"
                )

            if bot and admin_ids:
                for admin_id in admin_ids:
                    try:
                        await bot.send_message(
                            admin_id,
                            f"🔄 Bot GitHub'dan yangilandi (<code>{remote_hash[:7]}</code>) "
                            "va qayta ishga tushirilmoqda...",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass

            logger.info("Yangilanish muvaffaqiyatli yuklandi! Bot qayta ishga tushirilmoqda...")
            await dp.stop_polling()
            return True

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.debug(f"Auto-update tekshiruvida xatolik: {e}")
