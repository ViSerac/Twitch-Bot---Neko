"""Moderation and admin commands: bans, roles, command toggles, bot status."""

from __future__ import annotations

import logging
from datetime import datetime

from twitchAPI.chat import ChatCommand

from neko.config import settings
from neko.core import runtime
from neko.core.messaging import bot_active
from neko.db.pool import acquire_conn, db_fetch
from neko.db.users import is_user_role, modify_user_role


async def _is_admin_or_god(username: str) -> bool:
    username = username.lower()
    return await is_user_role(username, "is_admin") or await is_user_role(username, "is_god")


async def cmd_banuser(cmd: ChatCommand):
    if not await _is_admin_or_god(cmd.user.name):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
        return

    target_user = cmd.parameter.strip().lower()
    if not target_user:
        await cmd.chat.send_message(cmd.room.name, "Usage: !banuser <username> MAAAAN")
        return

    if await is_user_role(target_user, "is_banned"):
        await cmd.chat.send_message(cmd.room.name, f"{target_user} is already banned.")
        return

    await modify_user_role(target_user, "is_banned", True)
    await cmd.chat.send_message(cmd.room.name, f"{target_user} has been banned IHATEYOU")


async def cmd_unbanuser(cmd: ChatCommand):
    if not await _is_admin_or_god(cmd.user.name):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
        return

    target_user = cmd.parameter.strip().lower()
    if not target_user:
        await cmd.chat.send_message(cmd.room.name, "Usage: !unbanuser <username> MAAAAN")
        return

    if not await is_user_role(target_user, "is_banned"):
        await cmd.chat.send_message(cmd.room.name, f"{target_user} is not banned.")
        return

    await modify_user_role(target_user, "is_banned", False)
    await cmd.chat.send_message(cmd.room.name, f"{target_user} has been unbanned AngelThump")
    logging.info(f"{target_user} removed from banned users list.")


async def cmd_addadmin(cmd: ChatCommand):
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}.")
        return

    target_user = cmd.parameter.strip().lower()
    if not target_user:
        await cmd.chat.send_message(cmd.room.name, "Usage: !addadmin <username> MAAAAN")
        return

    if await is_user_role(target_user, "is_admin"):
        await cmd.chat.send_message(cmd.room.name, f"{target_user} is already an admin.")
        return

    await modify_user_role(target_user, "is_admin", True)
    await cmd.chat.send_message(cmd.room.name, f"{target_user} has been promoted to admin. BASED")


async def cmd_removeadmin(cmd: ChatCommand):
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}.")
        return

    target_user = cmd.parameter.strip().lower()
    if not target_user:
        await cmd.chat.send_message(cmd.room.name, "Usage: !removeadmin <username> MAAAAN")
        return

    if not await is_user_role(target_user, "is_admin"):
        await cmd.chat.send_message(cmd.room.name, f"{target_user} is not an admin.")
        return

    await modify_user_role(target_user, "is_admin", False)
    await cmd.chat.send_message(cmd.room.name, f"{target_user} has been demoted from admin. PotL")
    logging.info(f"🔧 {target_user} removed from admin role.")


async def cmd_gigapromote(cmd: ChatCommand):
    if not await _is_admin_or_god(cmd.user.name):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
        return

    target_user = cmd.parameter.strip().lower()
    if not target_user:
        await cmd.chat.send_message(cmd.room.name, "Usage: !gigapromote <username> MAAAAN")
        return

    if await is_user_role(target_user, "is_gigauser"):
        await cmd.chat.send_message(cmd.room.name, f"{target_user} is already a Giga User. GIGA")
        return

    await modify_user_role(target_user, "is_gigauser", True)
    await cmd.chat.send_message(cmd.room.name, f"{target_user} has been promoted to Giga User. GIGA")
    logging.info(f"🌟 {target_user} added to Giga Users.")


async def cmd_gigademote(cmd: ChatCommand):
    if not await _is_admin_or_god(cmd.user.name):
        await cmd.chat.send_message(cmd.room.name, f"Fuck you {cmd.user.name}")
        return

    target_user = cmd.parameter.strip().lower()
    if not target_user:
        await cmd.chat.send_message(cmd.room.name, "Usage: !gigademote <username> MAAAAN")
        return

    if not await is_user_role(target_user, "is_gigauser"):
        await cmd.chat.send_message(cmd.room.name, f"{target_user} is not a Giga User.")
        return

    await modify_user_role(target_user, "is_gigauser", False)
    await cmd.chat.send_message(cmd.room.name, f"{target_user} has been demoted from Giga User. PotL")
    logging.info(f"🌟 {target_user} removed from Giga Users.")


async def cmd_turnon(cmd_event: ChatCommand):
    room = cmd_event.room.name.lower()
    if not await _is_admin_or_god(cmd_event.user.name):
        await cmd_event.chat.send_message(room, f"Fuck you {cmd_event.user.name}")
        return

    command = cmd_event.parameter.strip().lower()
    if not command:
        await cmd_event.chat.send_message(room, "Usage: !turnon <command> MAAAAN")
        return

    async with acquire_conn() as conn:
        await conn.execute(
            "DELETE FROM disabled_commands WHERE command = $1 AND channel = $2", command, room
        )
    await cmd_event.chat.send_message(room, f"Command `{command}` enabled. Okay")


async def cmd_turnoff(cmd_event: ChatCommand):
    room = cmd_event.room.name.lower()
    if not await _is_admin_or_god(cmd_event.user.name):
        await cmd_event.chat.send_message(room, f"Fuck you {cmd_event.user.name}")
        return

    command = cmd_event.parameter.strip().lower()
    if not command:
        await cmd_event.chat.send_message(room, "Usage: !turnoff <command> MAAAAN")
        return

    async with acquire_conn() as conn:
        await conn.execute(
            """INSERT INTO disabled_commands (command, channel)
            VALUES ($1, $2)
            ON CONFLICT (command, channel) DO NOTHING""",
            command,
            room,
        )
    await cmd_event.chat.send_message(room, f"Command `{command}` disabled. Okay")


async def toggle_bot(cmd: ChatCommand):
    """!bot on/off for the current channel."""
    from neko.commands.registry import commands_to_register

    room = cmd.room.name.lower()
    if not await _is_admin_or_god(cmd.user.name):
        await cmd.chat.send_message(room, f"Fuck you {cmd.user.name}")
        return

    param = cmd.parameter.strip().lower() if cmd.parameter else None

    if param == "on":
        if bot_active.get(room, True):
            await cmd.chat.send_message(room, "Im already ON wtf Grumpge")
            return
        bot_active[room] = True
        runtime.disabled_commands.clear()
        await cmd.chat.send_message(room, f"Bot is now ON in {room}.")
        logging.info(f"🔵 Bot enabled in {room}")

    elif param == "off":
        if not bot_active.get(room, True):
            await cmd.chat.send_message(room, "Im already OFF Bedge")
            return
        bot_active[room] = False
        runtime.disabled_commands.update(commands_to_register.keys())
        runtime.disabled_commands.discard("bstatus")
        await cmd.chat.send_message(room, f"Bot is now OFF in {room}. Commands disabled.")
        logging.info(f"🔴 Bot disabled in {room}")

    else:
        await cmd.chat.send_message(room, "Usage: !bot <on/off> MAAAAN")


async def bstatus(cmd: ChatCommand):
    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        await cmd.chat.send_message(cmd.room, "You don't have permission to use this command. MAAAAN")
        return

    room_name_lower = cmd.room.name.lower()
    room_name = next(
        (channel for channel in settings.channels if channel.lower() == room_name_lower),
        cmd.room.name,
    )

    bot_state = "ON" if bot_active.get(room_name_lower, True) else "OFF"
    messages_sent = runtime.message_count.get(room_name_lower, 0)

    uptime = datetime.now() - runtime.START_TIME
    hours, remainder = divmod(uptime.seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    uptime_str = f"{uptime.days}d {hours}h {minutes}m {seconds}s"
    disabled_cmds = ", ".join(runtime.disabled_commands) if runtime.disabled_commands else "None"

    status_msg = (
        f"BOT STATUS | Room: {room_name} | State: {bot_state} | "
        f"Messages Sent: {messages_sent} | Uptime: {uptime_str} | "
        f"Disabled Commands: {disabled_cmds}"
    )
    try:
        await cmd.chat.send_message(room_name, status_msg)
    except Exception as e:
        logging.error(f"⚠️ ERROR sending !bstatus message: {e}")


async def thelist(cmd: ChatCommand):
    """Log every role list + top interactors to the console."""
    from neko.db.users import interaction_count

    if not await is_user_role(cmd.user.name.lower(), "is_god"):
        await cmd.chat.send_message(cmd.room, "You don't have permission to use this command. MAAAAN")
        return

    logging.info("📜 === USER ROLE LIST === 📜")

    async with acquire_conn() as conn:
        banned_users = await conn.fetch("SELECT username FROM users WHERE is_banned = TRUE")
        gigausers = await conn.fetch("SELECT username FROM users WHERE is_gigauser = TRUE")
        admins = await conn.fetch("SELECT username FROM users WHERE is_admin = TRUE")
        gods = await conn.fetch("SELECT username FROM users WHERE is_god = TRUE")

    for label, emoji, rows in (
        ("BANNED USERS", "🚫", banned_users),
        ("GIGA USERS", "🌟", gigausers),
        ("ADMINS", "🔧", admins),
        ("GODS", "👑", gods),
    ):
        if rows:
            logging.info(f"{emoji} {label} ({len(rows)}): {', '.join(u['username'] for u in rows)}")
        else:
            logging.info(f"{emoji} No {label.lower()}.")

    rows = await db_fetch("SELECT username, count FROM interactions")
    interaction_data = {r["username"]: r["count"] for r in rows if r.get("username")}
    top_users = sorted(interaction_data.items(), key=lambda x: x[1], reverse=True)[:10]
    if top_users:
        logging.info("🔥 TOP 10 USERS WHO INTERACT WITH THE BOT:")
        for rank, (user, count) in enumerate(top_users, start=1):
            logging.info(f"   {rank}. {user} - {count} interactions")
    else:
        logging.info("🔥 No recorded interactions yet.")

    await cmd.chat.send_message(cmd.room.name, "The list has been logged in the terminal. Looking")


async def adminlist(cmd_event: ChatCommand):
    async with acquire_conn() as conn:
        admins = await conn.fetch("SELECT username FROM users WHERE is_admin = TRUE")
    admin_list = ", ".join(row["username"] for row in admins) if admins else "No admins"
    await cmd_event.chat.send_message(cmd_event.room, f"Admins: {admin_list}")


async def gigauserlist(cmd_event: ChatCommand):
    async with acquire_conn() as conn:
        gigausers = await conn.fetch("SELECT username FROM users WHERE is_gigauser = TRUE")
    giga_list = ", ".join(user["username"] for user in gigausers) if gigausers else "No GigaUsers"
    await cmd_event.chat.send_message(cmd_event.room, f"GigaUsers: {giga_list}")


async def reload_commands(cmd_event: ChatCommand):
    from neko.commands.registry import commands_to_register

    if not await _is_admin_or_god(cmd_event.user.name):
        await cmd_event.chat.send_message(cmd_event.room.name, f"Fuck you {cmd_event.user.name}")
        return

    chat = cmd_event.chat
    success_count = 0
    for command, function in commands_to_register.items():
        try:
            chat.register_command(command, function)
            success_count += 1
        except Exception as e:
            logging.error(f"Error re-registering command '{command}': {e}")
    logging.info(f"✅ {success_count}/{len(commands_to_register)} commands successfully reloaded!")
    await cmd_event.chat.send_message(cmd_event.room, f"Reloaded {success_count}/{len(commands_to_register)} commands successfully!")
