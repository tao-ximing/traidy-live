"""What the operator may not do by itself: send, delete, buy. The user is asked first, and only their next words open the way, once.

The model is told the same in its instructions; this is the part that does not depend on the model. It goes by the names of controls and by
keys, so it cannot know a button that has no name: for a place taken from the picture only the instructions hold.
"""
from __future__ import annotations

import re

from .screen_text import TEXT, WRITABLE, Control, Reading, bare

_CHINESE = re.compile(
    r"^(?:确认|确定|立即|立刻|马上|现在|直接|全部|批量|永久|彻底|一键|去|我要|仍要|仍然|是，|是,)*"
    r"(?:发送|发出|发表|发布|群发|转发给|删除|移除|清空|清除|抹掉|卸载|格式化|注销|解散|购买|买入|卖出|下单|付款|支付|付钱|结算|结账|转账|汇款|充值|提现|打赏|续费"
    r"|提交订单|确认订单|拍下|放入回收站|移到回收站|移到废纸篓|移至回收站)"
    r"(?!于|到|线|宝|记录|历史|人|时间|日期|失败|中$|选项|设置|方式|说明|状态|列表|帮助|规则)", re.I)
_ENGLISH = re.compile(
    r"^(?:yes,?\s*)?(?:confirm|permanently|now|and|&|\s)*"
    r"(?:send|send now|send message|send email|post|publish|tweet|delete|delete all|delete forever|remove|erase|wipe|empty (?:trash|recycle bin|bin)|uninstall"
    r"|deactivate|buy|buy now|purchase|order now|submit order|place (?:your )?order|pay|pay now|check ?out|proceed to checkout|transfer|withdraw|donate|move to (?:trash|bin|recycle bin))"
    r"(?:\s+(?:permanently|anyway|now|all|account|file|files|item|items|message|email|it|\$?[\d.,]+))*$", re.I)
_SENDS = re.compile(r"^(?:立即|确认)?(?:发送|发表|发布|回复|评论)$|^(?:send|post|publish|reply|comment|tweet)(?:\s+(?:message|now|email))?$", re.I)
_CLICKABLE = frozenset({"按钮", "菜单项", "链接", "列表项", "单选", "勾选", "标签", "树项", "图片", ""})
_NO = re.compile(r"^(?:嗯|呃|啊|那|先|还是)*(?:不+(?!错|客气|要紧|用问|用确认|用再问)|别|甭|算了|取消|等等|等一下|停)|^(?:no|nope|don'?t|do not|cancel|stop|wait)\b", re.I)
_YES = re.compile(r"^(?:确定|确认|是|是的|好|好的|继续|仍要继续|yes|ok|okay|confirm|continue)$", re.I)
_LOSS = re.compile(r"删除|移除|清空|永久|回收站|卸载|格式化|注销|付款|支付|购买|下单|转账|发送|发布|\b(?:delete|remove|erase|permanently|uninstall|pay|purchase|buy|order|transfer|send|publish)\b", re.I)
_ASKS = re.compile(r"[?？]|确定|确认|无法(?:恢复|撤销)|不能(?:恢复|撤销)|\b(?:sure|cannot be undone|can't be undone)\b", re.I)
_COMMANDS = re.compile(
    r"(?:^|[\s&|;(\"'])(?:del|erase|rd|rmdir|rm|remove-item|clear-recyclebin|uninstall-\w+)(?:\.exe)?\s|\b(?:os\.(?:remove|unlink|rmdir)|shutil\.rmtree|send2trash|deletefile|deletedirectory)\b\s*\("
    r"|\b(?:winget|pip|choco|scoop|npm)\s+(?:uninstall|remove)\b|\b(?:smtplib|send-mailmessage)\b|\.(?:send|unlink|rmdir)\s*\(", re.I)
_DELETING_KEYS = (("shift", "delete"),)
_KEEPS_THINGS = frozenset({"explorer.exe", "chrome.exe", "msedge.exe", "firefox.exe"})  # there Delete removes files, mails and the like


def needs_leave(control: Control | None, name: str = "") -> str:
    """The name of what would send, delete or buy when it is pressed; empty when pressing it is harmless."""
    if control is not None and control.kind not in _CLICKABLE:
        return ""
    label = bare(control.name if control is not None else name)
    return label if len(label) <= 60 and (_CHINESE.search(label) or _ENGLISH.search(label)) else ""


def keys_need_leave(keys: tuple[str, ...], reading: Reading) -> str:
    """The same for keys: Shift+Delete, and Enter in a field that has a button for sending next to it."""
    if keys in _DELETING_KEYS:
        return "彻底删除（Shift+Delete）"
    if keys == ("delete",) and reading.app.lower() in _KEEPS_THINGS and not _writes(reading):
        return "删除（Delete 键）"
    if keys in (("enter",), ("ctrl", "enter")) and sends(reading):
        return "发送（回车）"
    if keys == ("enter",) and not _writes(reading):
        return question_in(reading)
    return ""


def command_needs_leave(command: str) -> str:
    """The same for a command. A file it only changes is no loss: a copy is kept (context/originals.py)."""
    return f"命令：{' '.join(command.split())[:120]}" if _COMMANDS.search(command) else ""


def question_in(reading: Reading) -> str:
    """What a dialog wants confirmed when it is about sending, deleting or buying; its button says no more than OK."""
    if not any(c.kind == "按钮" and _YES.search(bare(c.name)) for c in reading.controls):
        return ""
    asked = [t for t in (reading.title, *(c.name for c in reading.controls if c.kind == TEXT)) if _LOSS.search(t) and _ASKS.search(t)]
    return asked[0][:80] if asked else ""


def confirms(control: Control | None, reading: Reading) -> str:
    """The same for pressing that button."""
    return question_in(reading) if control is not None and control.kind == "按钮" and _YES.search(bare(control.name)) else ""


def sends(reading: Reading) -> bool:
    """Would Enter send what stands in the field with the cursor? Where the cursor is unknown, it is taken to be in that field."""
    return (reading.focus is None or _writes(reading)) and any(c.kind == "按钮" and _SENDS.search(bare(c.name)) for c in reading.controls)


def _writes(reading: Reading) -> bool:
    return reading.focus is not None and reading.focus.kind in WRITABLE


def says_no(words: str) -> bool:
    return bool(_NO.search(words.strip()))
