"""Shared automatic conversation title formatting."""


def format_chat_title(content):

    title = " ".join(content.split())

    if not title:
        return "New Chat"

    if len(title) > 60:
        return title[:59].rstrip() + "\u2026"

    return title
