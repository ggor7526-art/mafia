import asyncio
import random
from dataclasses import dataclass, field
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BotCommand,
)

BOT_TOKEN = "9234864687:AAGclvttue-wM3jDTA2oWT9FcY1CVzaYOwc"

# Գեղեցիկ թեմատիկ GIF-եր (կարող ես փոխարինել քո նախընտրած GIF հղումներով կամ file_id-ներով)
GIF_NIGHT = "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExN2x0dzB1a2M4dzl2M3l0cG10d2x6c2x6c2x6c2x6c2x6c2x6/3o7abKhOpu0NwenH3O/giphy.gif"
GIF_MORNING = "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExa3F3cG9uNHo4Z2x6c2x6c2x6c2x6c2x6c2x6c2x6/l0HlBO7eyXzSZkJri/giphy.gif"
GIF_VOTE = "https://media.giphy.com/media/v1.Y2lkPTc5MGI3NjExd2x6c2x6c2x6c2x6c2x6c2x6c2x6c2x6c2x6/26uf2YTgF5upTT4nm/giphy.gif"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


@dataclass
class Player:
    user_id: int
    name: str
    role: str = ""
    alive: bool = True
    last_healed_id: int | None = None


@dataclass
class Game:
    chat_id: int
    phase: str = "LOBBY"  # LOBBY, NIGHT, DAY_PROCESSING, DAY_VOTE, FINISHED
    day_count: int = 0
    players: dict[int, Player] = field(default_factory=dict)
    mafia_target: int | None = None
    doctor_target: int | None = None
    lover_target: int | None = None  # Ում մոտ է գնացել Սիրուհին
    maniac_target: int | None = None
    votes: dict[int, int] = field(default_factory=dict)
    vote_msg_id: int | None = None
    phase_task: asyncio.Task | None = None


games: dict[int, Game] = {}

COMMANDS_TEXT = (
    "📜 <b>Հասանելի հրամաններ՝</b>\n\n"
    "🎮 <code>/newgame</code> — սկսել նոր Մաֆիա խաղ (խմբում)\n"
    "🎭 <code>/roles</code> — տեսնել խաղի դերերը և կանոնները\n"
    "🛑 <code>/endgame</code> — դադարեցնել ընթացիկ խաղը\n"
    "❓ <code>/help</code> — բացել այս հրամանների ցանկը\n\n"
    "<i>Կարող ես նաև սեղմել «/» կոճակը մուտքագրման դաշտի կողքին։</i>"
)


def slash_button() -> InlineKeyboardButton:
    return InlineKeyboardButton(text="/ Հրամաններ", callback_data="show_commands")


async def send_stylish(
    chat_id: int,
    text: str,
    gif_url: str | None = None,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    if gif_url:
        try:
            return await bot.send_animation(
                chat_id=chat_id,
                animation=gif_url,
                caption=text,
                reply_markup=reply_markup,
                parse_mode="HTML",
            )
        except Exception:
            pass
    return await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=reply_markup,
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


def alive_players(game: Game) -> list[Player]:
    return [p for p in game.players.values() if p.alive]


def assign_roles(players: list[Player]) -> None:
    random.shuffle(players)
    count = len(players)

    mafia_count = 1 if count < 6 else (2 if count < 9 else 3)

    roles_pool: list[str] = ["Մաֆիա 🔫"] * mafia_count
    if count >= 4:
        roles_pool.append("Բժիշկ 🩺")
    if count >= 5:
        roles_pool.append("Կոմիսար 🕵️")
    if count >= 6:
        roles_pool.append("Սիրուհի 💋")
    if count >= 7:
        roles_pool.append("Մանիակ 🔪")

    while len(roles_pool) < count:
        roles_pool.append("Խաղաղ բնակիչ 👨‍🌾")

    random.shuffle(roles_pool)
    for player, role in zip(players, roles_pool):
        player.role = role


def role_description(role: str) -> str:
    descriptions = {
        "Մաֆիա 🔫": "Գիշերը թիմով ընտրում եք զոհին։ Ցերեկը ձևացրեք խաղաղ բնակիչ։",
        "Բժիշկ 🩺": "Գիշերը փրկում եք մեկ խաղացողի (չեք կարող երկու գիշեր անընդմեջ բուժել նույն մարդուն)։",
        "Կոմիսար 🕵️": "Գիշերը ստուգում եք մեկ խաղացողի՝ պարզելու համար՝ Մաֆիա՞ է, թե՞ ոչ։",
        "Սիրուհի 💋": "Գիշերը գնում եք ընտրված խաղացողի մոտ։ Այդ գիշեր դուք պաշտպանված եք մահից, բայց եթե այցելեք Մաֆիային կամ Մանիակին՝ կզոհվեք։",
        "Մանիակ 🔪": "Խաղում եք միայն ձեր համար։ Գիշերը կարող եք սպանել մեկին և հաղթել մնալով վերջինը։",
        "Խաղաղ բնակիչ 👨‍🌾": "Քաղաքի պաշտպանն եք։ Ցերեկը վերլուծեք և քվեարկեք Մաֆիայի դեմ։",
    }
    return descriptions.get(role, "")


def build_target_keyboard(targets: list[Player], prefix: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"🔹 {p.name}", callback_data=f"{prefix}:{p.user_id}")]
        for p in targets
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def all_night_actions_done(game: Game) -> bool:
    alive = alive_players(game)
    if any(p.role.startswith("Մաֆիա") for p in alive) and game.mafia_target is None:
        return False
    if any(p.role.startswith("Բժիշկ") for p in alive) and game.doctor_target is None:
        return False
    if any(p.role.startswith("Սիրուհի") for p in alive) and game.lover_target is None:
        return False
    if any(p.role.startswith("Մանիակ") for p in alive) and game.maniac_target is None:
        return False
    return True


@dp.callback_query(F.data == "show_commands")
async def cb_show_commands(callback: CallbackQuery) -> None:
    await callback.message.answer(COMMANDS_TEXT, parse_mode="HTML")
    await callback.answer()


@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(COMMANDS_TEXT, parse_mode="HTML")


@dp.message(CommandStart(deep_link=True))
async def start_deeplink(message: Message, command: CommandStart) -> None:
    try:
        chat_id = int(command.args)
    except (TypeError, ValueError):
        kb = InlineKeyboardMarkup(inline_keyboard=[[slash_button()]])
        await message.answer(
            "✨ Բարև։ Խաղին միանալու համար սեղմիր խմբում «Միանալ խաղին» կոճակը։",
            reply_markup=kb,
        )
        return

    game = games.get(chat_id)
    if not game or game.phase != "LOBBY":
        await message.answer("⏳ Այս խաղի հավաքագրումն արդեն ավարտվել է կամ խաղը չի գտնվել։")
        return

    user = message.from_user
    if user.id in game.players:
        await message.answer("✅ Դու արդեն գրանցված ես այս խաղում։ Սպասիր մեկնարկին։")
        return

    game.players[user.id] = Player(user_id=user.id, name=user.full_name)
    await message.answer("🎭 Դու հաջողությամբ միացար խաղին։ Հաջողություն քեզ։")
    await bot.send_message(
        chat_id,
        f"✨ <b>{user.full_name}</b> միացավ խաղին · <i>Մասնակիցներ՝ {len(game.players)}</i>",
        parse_mode="HTML",
    )


@dp.message(CommandStart())
async def start_normal(message: Message) -> None:
    kb = InlineKeyboardMarkup(inline_keyboard=[[slash_button()]])
    await message.answer(
        "🌃 <b>Բարի գալուստ Մաֆիա բոտ։</b>\n\n"
        "1️⃣ Ավելացրու ինձ քո Տելեգրամ խմբում\n"
        "2️⃣ Տուր ադմինի իրավունք\n"
        "3️⃣ Գրիր <code>/newgame</code> և սկսիր խաղը։",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.message(Command("roles"))
async def cmd_roles(message: Message) -> None:
    kb = InlineKeyboardMarkup(inline_keyboard=[[slash_button()]])
    text = (
        "🎭 <b>Խաղի դերերը՝</b>\n\n"
        "🔫 <b>Մաֆիա</b> — գիշերը ընտրում է զոհին։\n"
        "🩺 <b>Բժիշկ</b> — գիշերը փրկում է մեկին (երկու գիշեր անընդմեջ նույն մարդուն չի կարող)։\n"
        "🕵️ <b>Կոմիսար</b> — գիշերը ստուգում է խաղացողի դերը։\n"
        "💋 <b>Սիրուհի</b> — գիշերը գնում է ընտրված խաղացողի մոտ. պաշտպանված է, բայց Մաֆիայի կամ Մանիակի մոտ գնալիս կարող է զոհվել։\n"
        "🔪 <b>Մանիակ</b> — խաղում է իր համար և հաղթում է վերջինը մնալով։\n"
        "👨‍🌾 <b>Խաղաղ բնակիչ</b> — ցերեկը քվեարկում է կասկածյալների դեմ։"
    )
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@dp.message(Command("newgame"))
async def cmd_newgame(message: Message) -> None:
    if message.chat.type == "private":
        kb = InlineKeyboardMarkup(inline_keyboard=[[slash_button()]])
        await message.answer("❗ Նոր խաղ կարելի է սկսել միայն խմբում։", reply_markup=kb)
        return

    chat_id = message.chat.id
    if chat_id in games and games[chat_id].phase != "FINISHED":
        kb = InlineKeyboardMarkup(inline_keyboard=[[slash_button()]])
        await message.answer(
            "⚠️ Այս խմբում արդեն ընթացքի մեջ խաղ կա։ Փակելու համար՝ <code>/endgame</code>",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    game = Game(chat_id=chat_id)
    games[chat_id] = game

    bot_info = await bot.get_me()
    join_url = f"https://t.me/{bot_info.username}?start={chat_id}"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Միանալ խաղին", url=join_url)],
            [InlineKeyboardButton(text="▶️ Սկսել խաղը", callback_data=f"start_game:{chat_id}")],
            [slash_button()],
        ]
    )
    await message.answer(
        "✦ ━━━━━━━━━━━━━━━ ✦\n"
        "🎭 <b>ՄԱՖԻԱ · ՀԱՎԱՔԱԳՐՈՒՄ</b>\n"
        "✦ ━━━━━━━━━━━━━━━ ✦\n\n"
        "Հավաքվում ենք խաղալու։ Սեղմիր <b>«Միանալ խաղին»</b> կոճակը, "
        "որպեսզի ստանաս գաղտնի դերդ անձնական նամակով։\n\n"
        "<i>Նվազագույնը՝ 3 խաղացող։</i>",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.message(Command("endgame"))
async def cmd_endgame(message: Message) -> None:
    chat_id = message.chat.id
    game = games.get(chat_id)
    if game:
        if game.phase_task and not game.phase_task.done():
            game.phase_task.cancel()
        del games[chat_id]
        kb = InlineKeyboardMarkup(inline_keyboard=[[slash_button()]])
        await message.answer(
            "🛑 <b>Խաղը դադարեցվեց։</b> Շնորհակալություն մասնակցության համար։",
            reply_markup=kb,
            parse_mode="HTML",
        )


async def send_night_prompts(game: Game) -> None:
    game.phase = "NIGHT"
    game.day_count += 1
    game.mafia_target = None
    game.doctor_target = None
    game.lover_target = None
    game.maniac_target = None

    alive = alive_players(game)

    await send_stylish(
        game.chat_id,
        f"✦ ━━━━━━━━━━━━━━━ ✦\n"
        f"🌙 <b>ԳԻՇԵՐ #{game.day_count}</b>\n"
        f"✦ ━━━━━━━━━━━━━━━ ✦\n\n"
        f"Քաղաքի լույսերը հանգչում են... Գաղտնի քայլերի ժամանակն է։\n"
        f"👥 <i>Ողջ են՝ {', '.join(p.name for p in alive)}</i>",
        gif_url=GIF_NIGHT,
    )

    for p in alive:
        try:
            if game.day_count == 1:
                await bot.send_message(
                    p.user_id,
                    f"🎭 <b>Քո դերն է՝ {p.role}</b>\n\n<i>{role_description(p.role)}</i>",
                    parse_mode="HTML",
                )

            if p.role.startswith("Մաֆիա"):
                targets = [t for t in alive if not t.role.startswith("Մաֆիա")]
                if targets:
                    await bot.send_message(
                        p.user_id,
                        "🔫 <b>Գիշերային որս․</b> Ընտրիր զոհին՝",
                        reply_markup=build_target_keyboard(targets, f"mafia:{game.chat_id}"),
                        parse_mode="HTML",
                    )
            elif p.role.startswith("Բժիշկ"):
                targets = [t for t in alive if t.user_id != p.last_healed_id]
                if not targets:
                    targets = alive
                await bot.send_message(
                    p.user_id,
                    "🩺 <b>Բուժում․</b> Ընտրիր խաղացողին՝ այս գիշեր փրկելու համար՝",
                    reply_markup=build_target_keyboard(targets, f"doc:{game.chat_id}"),
                    parse_mode="HTML",
                )
            elif p.role.startswith("Կոմիսար"):
                targets = [t for t in alive if t.user_id != p.user_id]
                if targets:
                    await bot.send_message(
                        p.user_id,
                        "🕵️ <b>Հետաքննություն․</b> Ընտրիր խաղացողին՝ դերը պարզելու համար՝",
                        reply_markup=build_target_keyboard(targets, f"com:{game.chat_id}"),
                        parse_mode="HTML",
                    )
            elif p.role.startswith("Սիրուհի"):
                targets = [t for t in alive if t.user_id != p.user_id]
                if targets:
                    await bot.send_message(
                        p.user_id,
                        "💋 <b>Գիշերային այց․</b> Ընտրիր, ում մոտ ես գնալու այս գիշեր՝",
                        reply_markup=build_target_keyboard(targets, f"lover:{game.chat_id}"),
                        parse_mode="HTML",
                    )
            elif p.role.startswith("Մանիակ"):
                targets = [t for t in alive if t.user_id != p.user_id]
                if targets:
                    await bot.send_message(
                        p.user_id,
                        "🔪 <b>Մութ քայլ․</b> Ընտրիր թիրախին՝",
                        reply_markup=build_target_keyboard(targets, f"maniac:{game.chat_id}"),
                        parse_mode="HTML",
                    )
        except Exception:
            await bot.send_message(
                game.chat_id,
                f"⚠️ Չհաջողվեց անձնական նամակ ուղարկել <b>{p.name}</b>-ին։ Խնդրում եմ սեղմել /start բոտի հետ չաթում։",
                parse_mode="HTML",
            )

    game.phase_task = asyncio.create_task(night_timer(game))


async def night_timer(game: Game) -> None:
    try:
        await asyncio.sleep(35)
        if game.phase == "NIGHT":
            await resolve_night(game)
    except asyncio.CancelledError:
        pass


@dp.callback_query(F.data.startswith("start_game:"))
async def cb_start_game(callback: CallbackQuery) -> None:
    chat_id = int(callback.data.split(":")[1])
    game = games.get(chat_id)
    if not game or game.phase != "LOBBY":
        await callback.answer("Խաղն արդեն սկսված է կամ ավարտված։", show_alert=True)
        return

    if len(game.players) < 3:
        await callback.answer("Խաղը սկսելու համար պետք է առնվազն 3 խաղացող։", show_alert=True)
        return

    assign_roles(list(game.players.values()))
    await callback.message.edit_text(
        f"✨ <b>Խաղը մեկնարկեց։</b> Մասնակիցներ՝ <b>{len(game.players)}</b> հոգի։ Դերերն ուղարկվում են...",
        parse_mode="HTML",
    )
    await callback.answer()
    await send_night_prompts(game)


async def maybe_finish_night_early(game: Game) -> None:
    if game.phase == "NIGHT" and all_night_actions_done(game):
        if game.phase_task and not game.phase_task.done():
            game.phase_task.cancel()
        await asyncio.sleep(0.5)
        if game.phase == "NIGHT":
            await resolve_night(game)


@dp.callback_query(F.data.startswith("mafia:"))
async def cb_mafia(callback: CallbackQuery) -> None:
    _, chat_id_s, target_id_s = callback.data.split(":")
    game = games.get(int(chat_id_s))
    if not game or game.phase != "NIGHT":
        await callback.answer("Գիշերային փուլն ավարտվել է։", show_alert=True)
        return
    game.mafia_target = int(target_id_s)
    target = game.players[game.mafia_target]
    await callback.message.edit_text(f"🔫 Ընտրված զոհը՝ <b>{target.name}</b>", parse_mode="HTML")
    await callback.answer()
    await maybe_finish_night_early(game)


@dp.callback_query(F.data.startswith("doc:"))
async def cb_doc(callback: CallbackQuery) -> None:
    _, chat_id_s, target_id_s = callback.data.split(":")
    game = games.get(int(chat_id_s))
    if not game or game.phase != "NIGHT":
        await callback.answer("Գիշերային փուլն ավարտվել է։", show_alert=True)
        return
    target_id = int(target_id_s)
    game.doctor_target = target_id
    doc_player = game.players.get(callback.from_user.id)
    if doc_player:
        doc_player.last_healed_id = target_id
    target = game.players[target_id]
    await callback.message.edit_text(f"🩺 Այս գիշեր բուժում ես՝ <b>{target.name}</b>", parse_mode="HTML")
    await callback.answer()
    await maybe_finish_night_early(game)


@dp.callback_query(F.data.startswith("lover:"))
async def cb_lover(callback: CallbackQuery) -> None:
    _, chat_id_s, target_id_s = callback.data.split(":")
    game = games.get(int(chat_id_s))
    if not game or game.phase != "NIGHT":
        await callback.answer("Գիշերային փուլն ավարտվել է։", show_alert=True)
        return
    game.lover_target = int(target_id_s)
    target = game.players[game.lover_target]
    await callback.message.edit_text(f"💋 Այս գիշեր գնում ես՝ <b>{target.name}</b>-ի մոտ", parse_mode="HTML")
    await callback.answer()
    await maybe_finish_night_early(game)


@dp.callback_query(F.data.startswith("maniac:"))
async def cb_maniac(callback: CallbackQuery) -> None:
    _, chat_id_s, target_id_s = callback.data.split(":")
    game = games.get(int(chat_id_s))
    if not game or game.phase != "NIGHT":
        await callback.answer("Գիշերային փուլն ավարտվել է։", show_alert=True)
        return
    game.maniac_target = int(target_id_s)
    target = game.players[game.maniac_target]
    await callback.message.edit_text(f"🔪 Ընտրված թիրախը՝ <b>{target.name}</b>", parse_mode="HTML")
    await callback.answer()
    await maybe_finish_night_early(game)


@dp.callback_query(F.data.startswith("com:"))
async def cb_com(callback: CallbackQuery) -> None:
    _, chat_id_s, target_id_s = callback.data.split(":")
    game = games.get(int(chat_id_s))
    if not game or game.phase != "NIGHT":
        await callback.answer("Գիշերային փուլն ավարտվել է։", show_alert=True)
        return
    target = game.players[int(target_id_s)]
    is_mafia = target.role.startswith("Մաֆիա")
    verdict = "ՄԱՖԻԱ է 🔫" if is_mafia else "Մաֆիա ՉԷ ✅"
    await callback.message.edit_text(
        f"🕵️ <b>{target.name}</b> — {verdict}",
        parse_mode="HTML",
    )
    await callback.answer()


async def check_win(game: Game) -> bool:
    alive = alive_players(game)
    mafia_alive = [p for p in alive if p.role.startswith("Մաֆիա")]
    maniac_alive = [p for p in alive if p.role.startswith("Մանիակ")]
    town_alive = [p for p in alive if not p.role.startswith("Մաֆիա") and not p.role.startswith("Մանիակ")]

    if len(alive) == 1 and maniac_alive:
        game.phase = "FINISHED"
        await bot.send_message(
            game.chat_id,
            f"🔪🏆 <b>Հաղթեց Մանիակը՝ {maniac_alive[0].name}-ը։</b> Մյուս բոլորը դուրս մնացին։",
            parse_mode="HTML",
        )
        del games[game.chat_id]
        return True

    if not mafia_alive and not maniac_alive:
        game.phase = "FINISHED"
        await bot.send_message(
            game.chat_id,
            "🏆✨ <b>Հաղթեցին Խաղաղ բնակիչները։</b> Քաղաքը փրկվեց։",
            parse_mode="HTML",
        )
        del games[game.chat_id]
        return True

    if mafia_alive and len(mafia_alive) >= (len(town_alive) + len(maniac_alive)):
        game.phase = "FINISHED"
        mafia_names = ", ".join(p.name for p in mafia_alive)
        await bot.send_message(
            game.chat_id,
            f"🔫🏆 <b>Հաղթեց Մաֆիան։</b>\nՄաֆիայի կազմը՝ <b>{mafia_names}</b>",
            parse_mode="HTML",
        )
        del games[game.chat_id]
        return True

    return False


async def resolve_night(game: Game) -> None:
    game.phase = "DAY_PROCESSING"
    lines = [
        "✦ ━━━━━━━━━━━━━━━ ✦",
        f"☀️ <b>ԱՌԱՎՈՏ #{game.day_count}</b>",
        "✦ ━━━━━━━━━━━━━━━ ✦",
        "",
    ]

    casualties: list[Player] = []
    lover = next((p for p in game.players.values() if p.alive and p.role.startswith("Սիրուհի")), None)
    lover_visited_player = (
        game.players.get(game.lover_target)
        if (lover and game.lover_target and game.lover_target in game.players)
        else None
    )

    if lover and lover_visited_player and lover_visited_player.alive:
        if lover_visited_player.role.startswith("Մաֆիա") or lover_visited_player.role.startswith("Մանիակ"):
            if game.doctor_target != lover.user_id:
                casualties.append(lover)

    if game.mafia_target and game.mafia_target in game.players:
        victim = game.players[game.mafia_target]
        is_lover_away = bool(lover and game.lover_target == victim.user_id)
        protected_by_doc = game.doctor_target == victim.user_id
        if is_lover_away:
            lines.append(f"💋 <b>{victim.name}</b>-ի տանը դատարկ էր այս գիշեր՝ հարձակումը չստացվեց։")
        elif protected_by_doc:
            lines.append(f"🩺 Այս գիշեր <b>{victim.name}</b>-ի վրա հարձակում է եղել, բայց Բժիշկը փրկել է նրան։")
        elif victim not in casualties:
            casualties.append(victim)

    if game.maniac_target and game.maniac_target in game.players:
        m_victim = game.players[game.maniac_target]
        is_lover_away = bool(lover and game.lover_target == m_victim.user_id)
        if is_lover_away:
            lines.append(f"💋 Մանիակը գնացել էր <b>{m_victim.name}</b>-ի հետևից, բայց նրան տեղում չգտավ։")
        elif game.doctor_target == m_victim.user_id:
            lines.append(f"🩺 Բժիշկը ժամանակին օգնության հասավ <b>{m_victim.name}</b>-ին։")
        elif m_victim not in casualties:
            casualties.append(m_victim)

    if not casualties:
        lines.append("🌙 Գիշերն անցավ առանց զոհերի։ Քաղաքը շունչ քաշեց։")
    else:
        for c in casualties:
            if c.alive:
                c.alive = False
                lines.append(f"💀 Այս գիշեր զոհվեց <b>{c.name}</b>-ը — <i>{c.role}</i>։")

    await send_stylish(game.chat_id, "\n".join(lines), gif_url=GIF_MORNING)

    if await check_win(game):
        return

    await start_voting(game)


async def start_voting(game: Game) -> None:
    game.phase = "DAY_VOTE"
    game.votes.clear()
    alive = alive_players(game)

    kb = build_target_keyboard(alive, f"vote:{game.chat_id}")
    sent = await send_stylish(
        game.chat_id,
        "✦ ━━━━━━━━━━━━━━━ ✦\n"
        "🗳 <b>ՑԵՐԵԿԱՅԻՆ ՔՎԵԱՐԿՈՒԹՅՈՒՆ</b>\n"
        "✦ ━━━━━━━━━━━━━━━ ✦\n\n"
        "Քննարկեք և ընտրեք կասկածյալին (30 վրկ)։",
        gif_url=GIF_VOTE,
        reply_markup=kb,
    )
    game.vote_msg_id = sent.message_id
    game.phase_task = asyncio.create_task(voting_timer(game))


async def voting_timer(game: Game) -> None:
    try:
        await asyncio.sleep(30)
        if game.phase == "DAY_VOTE":
            await finish_voting(game)
    except asyncio.CancelledError:
        pass


@dp.callback_query(F.data.startswith("vote:"))
async def cb_vote(callback: CallbackQuery) -> None:
    _, chat_id_s, target_id_s = callback.data.split(":")
    game = games.get(int(chat_id_s))
    if not game or game.phase != "DAY_VOTE":
        await callback.answer("Քվեարկությունն ավարտվել է։", show_alert=True)
        return

    voter_id = callback.from_user.id
    if voter_id not in game.players or not game.players[voter_id].alive:
        await callback.answer("Դու չես կարող քվեարկել։", show_alert=True)
        return

    game.votes[voter_id] = int(target_id_s)
    await callback.answer("Ձայնդ ընդունվեց ✅")


async def finish_voting(game: Game) -> None:
    if not game.votes:
        await bot.send_message(game.chat_id, "🤷 Ձայներ չեն գրանցվել, այսօր ոչ ոք չի վտարվել։")
    else:
        counts: dict[int, int] = {}
        for target_id in game.votes.values():
            counts[target_id] = counts.get(target_id, 0) + 1

        top_target_id, top_votes = max(counts.items(), key=lambda x: x[1])
        tied = [tid for tid, c in counts.items() if c == top_votes]

        if len(tied) > 1:
            await bot.send_message(game.chat_id, "⚖️ Ձայները հավասար են, քաղաքը որոշում չկայացրեց։")
        else:
            evicted = game.players[top_target_id]
            evicted.alive = False
            await bot.send_message(
                game.chat_id,
                f"⚖️ Քվեարկության արդյունքում վտարվեց <b>{evicted.name}</b>-ը — <i>{evicted.role}</i> (<b>{top_votes}</b> ձայն)։",
                parse_mode="HTML",
            )

    if await check_win(game):
        return

    await send_night_prompts(game)


async def main() -> None:
    await bot.set_my_commands([
        BotCommand(command="newgame", description="Սկսել նոր Մաֆիա խաղ"),
        BotCommand(command="roles", description="Տեսնել դերերը և կանոնները"),
        BotCommand(command="endgame", description="Դադարեցնել ընթացիկ խաղը"),
        BotCommand(command="help", description="Հրամանների ցանկ"),
    ])
    print("Մաֆիա բոտը (/ Հրամաններ կոճակով և մենյուով) միացված է...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())