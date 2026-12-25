    """Единая точка отправки данных в архив, включая повторные попытки."""
    await require_forum_chat(bot, chat_id, owner_id, scope)
    kwargs["protect_content"] = True
    if method.__name__ == "send_message":
        from aiogram.types import LinkPreviewOptions
        kwargs["link_preview_options"] = LinkPreviewOptions(is_disabled=True)
    return await method(chat_id, **kwargs)


def private_message(message):
    return bool(
        message.from_user and not message.from_user.is_bot and not message.sender_chat
        and message.chat.type == "private" and message.chat.id == message.from_user.id
    )


def private_or_forum_setup(message):
    """Команды и ответы с персональными данными остаются в личном чате."""
    if not message.from_user or message.from_user.is_bot or message.sender_chat:
        return False
    if message.chat.type == "private":
        return private_message(message)
    text = (message.text or "").split()
    return bool(
        message.chat.type == "supergroup"
        and is_main_bot(message.bot)
        and text
        and text[0].split("@", 1)[0] == "/setforum"
        and not message.forward_origin
    )


def private_callback(callback):
    from aiogram.types import Message
    return (
        isinstance(callback.message, Message)
        and callback.message.chat.type == "private"
        and callback.message.chat.id == callback.from_user.id
        and not callback.from_user.is_bot
    )


def install_private_filters(dp, forum_router):
    dp.message.filter(private_or_forum_setup)
    dp.callback_query.filter(private_callback)
    for router in dp.sub_routers:
        if router is not forum_router:
            router.message.filter(private_message)
