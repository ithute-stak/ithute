"""Compatibility entry points with the host Redis connection."""
from app.services.mail_settings import preferences
from app.services.webmail import _redis

ThemeChange = preferences.ThemeChange
SidebarChange = preferences.SidebarChange


def appearance(response, address, source, change=None):
    return preferences.appearance(_redis, response, address, source, change)


def sidebar(response, address, source, change=None):
    return preferences.sidebar(_redis, response, address, source, change)
