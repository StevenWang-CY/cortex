"""What programs and pages are to somebody who works. :mod:`~.fronts` says what follows.

Whatever stands in none of the tables is work: an editor, a document, a site that nobody here
knows. So a page beside the work that is not sorted yet makes time look divided.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from urllib.parse import urlsplit

from cortex.services.estimate.fronts import Role


def role_of_program(identifier: str) -> Role:
    """``identifier`` is what macOS calls a program: ``com.apple.Terminal``."""

    return _PROGRAMS.get(identifier, "work")


def is_read(identifier: str) -> bool:
    """Whether this program shows what is read or watched. A page in a browser always is, and
    a file in an editor never."""

    return identifier in _READ


def role_of_page(kind: str, site: str = "") -> Role:
    """``kind`` and ``site`` are ``tab_type`` and ``url`` of a ``TabInfo``.

    The browser has no kind for mail, news and shops, and calls whatever it does not know
    ``other``. So what the table of sites says comes first.
    """

    host = (urlsplit(site).hostname or "").split(".")
    names = (".".join(host[place:]) for place in range(len(host)))
    return next((_SITES[name] for name in names if name in _SITES), _KINDS.get(kind, "work"))


_KINDS: Mapping[str, Role] = MappingProxyType(
    {
        "ai_assistant": "help",
        "code_host": "help",
        "documentation": "help",
        "educational": "work",
        "entertainment": "aside",
        "other": "work",
        "reference": "help",
        "social": "aside",
        "video": "aside",
    }
)
"""Every kind that ``kinds.ts`` of the browser's extension tells. ``educational`` are courses and
problems to solve, and that is what somebody works on."""

_SORTED: tuple[tuple[Role, str], ...] = (
    # Mail, chat, calls and appointments.
    ("aside", """
        app.fastmail.com calendar.google.com chat.google.com linkedin.com mail.google.com
        mail.proton.me mail.qq.com mail.yahoo.com meet.google.com messenger.com outlook.live.com
        outlook.office.com outlook.office365.com web.telegram.org whatsapp.com wx.qq.com zoom.us
    """),
    # News.
    ("aside", """
        163.com 36kr.com bbc.co.uk bbc.com cnn.com lemonde.fr news.google.com
        news.ycombinator.com nytimes.com reuters.com sina.com.cn sohu.com spiegel.de
        theguardian.com theverge.com toutiao.com washingtonpost.com
    """),
    # Shops.
    ("aside", """
        aliexpress.com ebay.com etsy.com jd.com taobao.com tmall.com www.amazon.co.uk
        www.amazon.com www.amazon.de
    """),
    # Films, music, games and what other people do.
    ("aside", """
        bilibili.com bsky.app chess.com disneyplus.com douban.com douyin.com iqiyi.com
        lichess.org open.spotify.com pinterest.com primevideo.com steampowered.com threads.com
        tieba.baidu.com v.qq.com weibo.com xiaohongshu.com youku.com
    """),
    # Searches, and other languages.
    ("help", """
        baidu.com bing.com deepl.com ecosia.org kagi.com search.brave.com so.com sogou.com
        startpage.com translate.google.com
    """),
    # Answers and explanations. The browser calls some of them educational, like courses.
    ("help", """
        arxiv.org askubuntu.com cnblogs.com cppreference.com csdn.net dev.to dl.acm.org
        geeksforgeeks.org ieeexplore.ieee.org juejin.cn learn.microsoft.com mathoverflow.net
        medium.com openreview.net paperswithcode.com quora.com runoob.com segmentfault.com
        serverfault.com stackexchange.com stackoverflow.com superuser.com w3schools.com zhihu.com
    """),
    # Assistants.
    ("help", """
        aistudio.google.com chat.mistral.ai claude.com deepseek.com doubao.com grok.com kimi.com
        notebooklm.google.com qwen.ai tongyi.com yuanbao.tencent.com
    """),
    # Where code and packages lie.
    ("help", "crates.io gitee.com hub.docker.com huggingface.co npmjs.com pypi.org"),
    # On this Mac.
    ("tool", "0.0.0.0 127.0.0.1 ::1 localhost"),
    # Documents that are written there. The browser takes them for documentation.
    ("work", "doc.weixin.qq.com docs.google.com docs.qq.com"),
)

_SITES: Mapping[str, Role] = MappingProxyType(
    {site: role for role, sites in _SORTED for site in sites.split()}
)
"""Each with everything below it: ``csdn.net`` is ``blog.csdn.net`` as well. The longest name
counts, so ``tieba.baidu.com`` is not ``baidu.com``."""

_PROGRAMS: Mapping[str, Role] = MappingProxyType(
    {
        # Mail, chat, calls and appointments.
        "com.alibaba.DingTalkMac": "aside",
        "com.apple.FaceTime": "aside",
        "com.apple.MobileSMS": "aside",
        "com.apple.iCal": "aside",
        "com.apple.mail": "aside",
        "com.apple.reminders": "aside",
        "com.electron.lark": "aside",
        "com.hnc.Discord": "aside",
        "com.larksuite.larkApp": "aside",
        "com.microsoft.Outlook": "aside",
        "com.microsoft.teams2": "aside",
        "com.mimestream.Mimestream": "aside",
        "com.tencent.WeWorkMac": "aside",
        "com.tencent.meeting": "aside",
        "com.tencent.qq": "aside",
        "com.tencent.xinWeChat": "aside",
        "com.tinyspeck.slackmacgap": "aside",
        "net.whatsapp.WhatsApp": "aside",
        "org.whispersystems.signal-desktop": "aside",
        "ru.keepcoder.Telegram": "aside",
        "us.zoom.xos": "aside",
        # Music, films, news, games and shops. And the settings, which belong to nothing.
        "com.apple.AppStore": "aside",
        "com.apple.Music": "aside",
        "com.apple.Photos": "aside",
        "com.apple.QuickTimePlayerX": "aside",
        "com.apple.TV": "aside",
        "com.apple.news": "aside",
        "com.apple.podcasts": "aside",
        "com.apple.stocks": "aside",
        "com.apple.systempreferences": "aside",
        "com.apple.weather": "aside",
        "com.colliderli.iina": "aside",
        "com.spotify.client": "aside",
        "com.valvesoftware.steam": "aside",
        "org.videolan.vlc": "aside",
        # Whatever is looked up, read or kept beside the work.
        "com.adobe.Acrobat.Pro": "help",
        "com.adobe.Reader": "help",
        "com.anthropic.claudefordesktop": "help",
        "com.apple.Dictionary": "help",
        "com.apple.Notes": "help",
        "com.apple.Preview": "help",
        "com.apple.Stickies": "help",
        "com.apple.calculator": "help",
        "com.apple.finder": "help",
        "com.kapeli.dashdoc": "help",
        "com.openai.chat": "help",
        "com.readdle.PDFExpert-Mac": "help",
        "md.obsidian": "help",
        "net.shinyfrog.bear": "help",
        "net.sourceforge.skim-app.skim": "help",
        "org.zotero.zotero": "help",
        # Terminals, databases, simulators, and what looks after a repository.
        "com.DanPristupov.Fork": "tool",
        "com.apple.Console": "tool",
        "com.apple.Terminal": "tool",
        "com.apple.iphonesimulator": "tool",
        "com.docker.docker": "tool",
        "com.github.GitHubClient": "tool",
        "com.github.wez.wezterm": "tool",
        "com.googlecode.iterm2": "tool",
        "com.mitchellh.ghostty": "tool",
        "com.postmanlabs.mac": "tool",
        "com.sequel-ace.sequel-ace": "tool",
        "com.tinyapp.TablePlus": "tool",
        "dev.warp.Warp-Stable": "tool",
        "net.kovidgoyal.kitty": "tool",
        "org.alacritty": "tool",
        "org.jkiss.dbeaver.core.product": "tool",
    }
)

_READ = frozenset(
    {
        # Documents, books and slides.
        "com.adobe.Acrobat.Pro",
        "com.adobe.Reader",
        "com.amazon.Lassen",
        "com.apple.Preview",
        "com.apple.iBooksX",
        "com.apple.iWork.Keynote",
        "com.apple.iWork.Pages",
        "com.apple.news",
        "com.kapeli.dashdoc",
        "com.microsoft.Powerpoint",
        "com.microsoft.Word",
        "com.readdle.PDFExpert-Mac",
        "net.sourceforge.skim-app.skim",
        "org.zotero.zotero",
        # Films.
        "com.apple.QuickTimePlayerX",
        "com.apple.TV",
        "com.colliderli.iina",
        "org.videolan.vlc",
    }
)
