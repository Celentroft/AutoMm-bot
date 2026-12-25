"""
Draws a card of the bot like Discord does, from the same components that Discord receives.

Used by the website for the deal that people can play, and by tools/preview.py for the pictures of the README.
"""
import re
from html import escape
from typing import Any, Callable, Dict, List

STYLES = {"### ": "title", "# ": "huge", "-# ": "sub"}


def coin_name(emoji: str) -> str:
    """The emojis of the bot are named like "btc_1a2b3c", see functions/emojis.py"""
    return re.sub(r"_[0-9a-f]{6}$", "", emoji)


class cardHtml:
    def __init__(self, names: Dict[int, str], picture: Callable[[str], str], coin: Callable[[str], str]) -> None:
        self.names = names          # who is behind each id
        self.picture = picture      # "step-pay.png" > the address of the picture
        self.coin = coin            # "btc" > the address of the icon

    # ---------------------------------------------------------------------- texts
    def markdown(self, text: str) -> str:
        out: List[str] = []
        for i, block in enumerate(re.split(r"```(.*?)```", text, flags=re.S)):
            if i % 2:
                out.append(f"<pre>{escape(block)}</pre>")
                continue
            quote: List[str] = []
            for line in [*block.strip("\n").split("\n"), ""]:
                if line.startswith("> "):
                    quote.append(self.line(line[2:]))
                    continue
                if quote:
                    out.append(f"<blockquote>{''.join(quote)}</blockquote>")
                    quote = []
                if line:
                    out.append(self.line(line))
        return "".join(out)

    def line(self, text: str) -> str:
        for mark, name in STYLES.items():
            if text.startswith(mark):
                return f'<div class="{name}">{self._inline(text[len(mark):])}</div>'
        return f"<div>{self._inline(text)}</div>"

    def _inline(self, text: str) -> str:
        done: List[str] = []

        def keep(html: str) -> str:
            """What is finished waits here, so that no rule after this one reads it again."""
            done.append(html)
            return f"\0{len(done) - 1}\0"
        # First what a member typed: every special character of it has a \ in front
        text = re.sub(r"\\(.)", lambda m: keep(escape(m[1])), text)
        text = re.sub(r"`([^`]+)`", lambda m: keep(f"<code>{escape(m[1])}</code>"), text)
        text = re.sub(r"<@&?(\d+)>", lambda m: keep(f'<span class="at">@{escape(self.names.get(int(m[1]), "staff"))}</span>'), text)
        text = re.sub(r"<a?:(\w+):\d+>", lambda m: keep(self._icon(m[1])), text)
        text = re.sub(r"<t:(\d+):R>", lambda m: keep('<span class="at">in 58 minutes</span>'), text)
        text = re.sub(r"<t:(\d+):\w>", lambda m: keep(f'<span class="at" data-time="{m[1]}">18:42</span>'), text)
        text = re.sub(r"\[(.+?)\]\(<.+?>\)", lambda m: keep(f'<span class="url">{escape(m[1])}</span>'), text)
        text = escape(text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
        text = re.sub(r"\*(.+?)\*", r"<i>\1</i>", text)
        while "\0" in text:
            text = re.sub("\0(\\d+)\0", lambda m: done[int(m[1])], text)
        return text

    def _icon(self, name: str) -> str:
        return f'<img class="e" src="{escape(self.coin(coin_name(name)))}" width="22" height="22" alt="">'

    def _emoji(self, data: Dict[str, Any] | None) -> str:
        if not data:
            return ""
        return self._icon(data["name"]) if data.get("id") else f'<span aria-hidden="true">{escape(data["name"])}</span>'

    # ----------------------------------------------------------------- components
    def draw(self, component: Dict[str, Any]) -> str:
        """`data-do` says what a button or a menu does: the second word of its custom_id."""
        action = escape((component.get("custom_id") or "").split(":")[1:2][0]) if ":" in (component.get("custom_id") or "") else ""
        inside = component.get("components", [])
        match component["type"]:
            case 17:
                # A <rect> and not a style="", that the security policy of the site refuses
                color = f'<svg class="bar" aria-hidden="true"><rect width="4" height="100%" fill="#{component.get("accent_color") or 0:06x}"/></svg>'
                return f'<div class="card">{color}{"".join(map(self.draw, inside))}</div>'
            case 12:
                item = component["items"][0]
                source = self.picture(item["media"]["url"].removeprefix("attachment://"))
                return f'<img class="banner" src="{escape(source)}" width="1200" height="300" alt="{escape(item.get("description") or "")}">'
            case 10:
                return f"<div>{self.markdown(component['content'])}</div>"
            case 14:
                return "<hr>"
            case 1:
                return f'<div class="row">{"".join(map(self.draw, inside))}</div>'
            case 2:
                off = " disabled" if component.get("disabled") else ""
                text = f"{self._emoji(component.get('emoji'))}{escape(component['label'])}"
                return f'<button type="button" class="b b{component["style"]}" data-do="{action}"{off}>{text}</button>'
            case 3:
                return self._menu(component, action)
            case _:
                values = [self.names[int(v["id"])] for v in component.get("default_values", [])]
                return f'<div class="s{"" if values else " unset"}">{escape(values[0] if values else component["placeholder"])}</div>'

    def _menu(self, component: Dict[str, Any], action: str) -> str:
        chosen = [o for o in component["options"] if o.get("default")]
        if component.get("max_values", 1) > 1:
            chips = "".join(f'<span class="chip">{self._emoji(o.get("emoji"))} {escape(o["label"])}</span>' for o in chosen)
            return f'<div class="s many">{chips}</div>'
        look = f"<span>{escape(component['placeholder'])}</span>"
        if chosen:
            one = chosen[0]
            look = f"{self._emoji(one.get('emoji'))}<b>{escape(one['label'])}</b><small>{escape(one.get('description') or '')}</small>"
        # The real menu is on top and invisible: it looks like Discord, and opens like the phone or the computer does it
        options = "" if chosen else '<option value="" selected disabled hidden></option>'
        for o in component["options"]:
            about = f" ・ {o['description']}" if o.get("description") else ""
            options += f'<option value="{escape(o["value"])}"{" selected" if o in chosen else ""}>{escape(o["label"] + about)}</option>'
        select = f'<select data-do="{action}" aria-label="{escape(component["placeholder"])}">{options}</select>'
        return f'<label class="s{"" if chosen else " unset"}">{look}{select}</label>'
