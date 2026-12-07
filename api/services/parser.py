"""parser.py: скачивает страницы по ссылкам и сохраняет их текст в Markdown.

Вход:  список URL ["https://...", ...]
Выход: путь к файлу output/sources_<id>.md

Тип каждой ссылки определяется автоматически:
  Telegram-канал, ea.com, swgoh.gg, незнакомый сайт (лента / список новостей / статья).
У лент, каналов и списков новостей берётся самый свежий пост и проверяется возраст.
Если страница самой свежей записи не открылась, берётся следующая (до MAX_TRIES записей).
Обычная статья берётся всегда.
"""

import html as htmllib
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse
from uuid import uuid4

import feedparser  # разбирает RSS/Atom
import trafilatura  # скачивает страницу и вырезает из неё основной текст

# Папка для результатов. Создаётся в текущей рабочей директории процесса.
OUTPUT_DIR = Path("output")

# Пост старше этого возраста (в часах) пропускается
MAX_AGE_HOURS = 24

# Сколько последних записей списка пробуем открыть, если свежие не открываются
MAX_TRIES = 3

# Заголовки обычного браузера: иначе часть сайтов отвечает 403
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}


class NoFreshPost(RuntimeError):
    """Штатная ситуация: свежих постов нет, публиковать нечего."""


# ---------------------------------------------------------------- загрузка


def download(url, timeout=15):
    """Скачивает страницу с браузерными заголовками. При 403 делает один повтор."""
    req = urllib.request.Request(url, headers=HEADERS)
    data = charset = None
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read(30_000_000)
                charset = r.headers.get_content_charset() or "utf-8"
            break
        except urllib.error.HTTPError as e:
            if e.code != 403 or attempt == 2:
                raise
    try:
        return data.decode(charset, errors="replace")
    except LookupError:  # неизвестная кодировка в заголовке
        return data.decode("utf-8", errors="replace")


# ------------------------------------------------------ определение типа


def host_of(url):
    """Имя сайта из ссылки (работает и для ссылок без https://)."""
    u = url.strip()
    if "://" not in u:
        u = "https://" + u
    return (urlparse(u).hostname or "").lower()


def in_domain(host, domain):
    return host == domain or host.endswith("." + domain)


def is_telegram(url):
    return url.strip().startswith("@") or host_of(url) in ("t.me", "telegram.me")


def pick_structure(url):
    """Для известных сайтов возвращает функцию разбора списка новостей, иначе None."""
    host = host_of(url)
    if in_domain(host, "ea.com"):
        return from_json_list
    if in_domain(host, "swgoh.gg"):
        return from_time_cards
    return None


# ------------------------------------------------------ общие помощники


def plain(s):
    """HTML-фрагмент -> простой текст: без тегов, с раскодированными &amp; и т. п."""
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", htmllib.unescape(s)).strip()


def article_text(html):
    """Основной текст страницы в Markdown. Не нашёлся -> None."""
    text = trafilatura.extract(
        html,
        output_format="markdown",
        include_links=True,
        include_tables=True,
    )
    return text.strip() if text and text.strip() else None


# ------------------------------------------- ветки: каждая возвращает пост
# Пост: {"date": datetime UTC или None, "url": ссылка на пост, "text": текст}

# Служебные адреса t.me, которые не являются именами каналов
TELEGRAM_RESERVED = {
    "joinchat",
    "addstickers",
    "addemoji",
    "addlist",
    "share",
    "proxy",
    "socks",
    "login",
    "setlanguage",
    "boost",
    "iv",
    "c",
}


def telegram_channel(url):
    """Имя публичного канала из @имя, t.me/имя, t.me/s/имя, t.me/имя/123."""
    u = url.strip()
    if u.startswith("@"):
        name = u[1:]
    else:
        path = urlparse(u if "://" in u else "https://" + u).path
        parts = [p for p in path.split("/") if p]
        if parts and parts[0] == "s":  # адрес веб-версии t.me/s/имя
            parts = parts[1:]
        name = parts[0] if parts else ""
    if (
        not re.fullmatch(r"[A-Za-z0-9_]{3,64}", name)
        or name.lower() in TELEGRAM_RESERVED
    ):
        raise ValueError(f"не похоже на публичный канал Telegram: {url}")
    return name


def telegram_text(fragment):
    """HTML текста поста -> простой текст: <br> в переносы строк, теги убраны, сущности раскодированы."""
    s = re.sub(r"<br\s*/?>", "\n", fragment)
    s = re.sub(r"<[^>]+>", "", s)
    s = htmllib.unescape(s).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in s.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse_telegram(page, channel):
    """Страница t.me/s/<канал> -> самый свежий пост по дате. Постов нет -> None."""
    posts = []
    for block in page.split("tgme_widget_message_wrap")[1:]:
        t = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        if not t:
            continue
        try:
            date = datetime.fromisoformat(t.group(1))
        except ValueError:
            continue
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        date = date.astimezone(UTC)

        pid = re.search(r'data-post="[^"/]+/(\d+)"', block)
        link = (
            f"https://t.me/{channel}/{pid.group(1)}"
            if pid
            else f"https://t.me/{channel}"
        )

        # Текст самого поста. Блок с цитатой ответа (reply) пропускаем.
        text = ""
        for m in re.finditer(
            r'<div class="([^"]*tgme_widget_message_text[^"]*)"[^>]*>(.*?)</div>',
            block,
            re.DOTALL,
        ):
            if "reply" not in m.group(1):
                text = telegram_text(m.group(2))
                break
        posts.append({"date": date, "url": link, "text": text})
    return max(posts, key=lambda p: p["date"]) if posts else None


def from_telegram(url):
    """Самый свежий пост публичного канала (через веб-версию t.me/s/<канал>)."""
    channel = telegram_channel(url)
    post = parse_telegram(download(f"https://t.me/s/{channel}"), channel)
    if not post:
        raise RuntimeError(
            "в канале не найдено постов (веб-версия отключена или канал пуст)"
        )
    return post


def news_post(date, link, title, summary=""):
    """Пост из записи списка. Страница не открылась -> исключение.

    Основной вариант: полный текст статьи по ссылке.
    Запасной (страница открылась, а текст не вырезался): заголовок и описание из списка.
    """
    text = article_text(download(link))
    if not text:
        text = "\n\n".join(p for p in (f"# {title}" if title else "", summary) if p)
    return {"date": date, "url": link, "text": text}


def first_open(candidates):
    """candidates: [(дата, ссылка, заголовок, описание), ...] от самой свежей к старой.

    Берёт первую запись, страница которой открылась. Пробует не больше MAX_TRIES записей.
    """
    if not candidates:
        raise RuntimeError("нет кандидатов для открытия")
    tried = candidates[:MAX_TRIES]
    last = None
    for date, link, title, summary in tried:
        try:
            return news_post(date, link, title, summary)
        except Exception as e:
            last = e
            print(f"[parser] страница не открылась: {link} ({e})", file=sys.stderr)
    raise RuntimeError(
        f"не открылась ни одна из {len(tried)} последних записей ({last})"
    )


def from_rss(url, html):
    """Лента RSS/Атом: берёт самую свежую запись, страница которой открылась. Это не лента -> None."""
    feed = feedparser.parse(html)
    if not feed.entries:
        return None

    def when(entry):
        t = entry.get("published_parsed") or entry.get("updated_parsed")  # уже в UTC
        return datetime(*t[:6], tzinfo=UTC) if t else None

    # Запись без ссылки открыть нельзя, поэтому она не считается постом
    pairs = [(when(e), e) for e in feed.entries if e.get("link")]
    dated = sorted((p for p in pairs if p[0]), key=lambda p: p[0], reverse=True)
    ordered = dated + [p for p in pairs if not p[0]]  # записи без даты идут в конце

    candidates = []
    for date, e in ordered:
        content = e.get("content")
        body = plain(content[0].get("value") if content else e.get("summary"))
        candidates.append((date, urljoin(url, e["link"]), plain(e.get("title")), body))
    if not candidates:
        return None
    return first_open(candidates)


# Ключи, под которыми в JSON сайтов лежит дата публикации
DATE_KEYS = ("publishingDate", "publishedAt", "publishDate", "datePublished", "date")


def parse_date(value):
    """Строка ISO 8601 -> datetime в UTC. Не дата -> None. Без пояса считаем UTC."""
    if not isinstance(value, str):
        return None
    try:
        d = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=UTC)
    return d.astimezone(UTC)


def find_news_list(obj):
    """Ищет в JSON список новостей: не меньше 3 записей с title, slug и датой.

    Возвращает [(дата UTC, запись), ...] или None.
    """
    if isinstance(obj, list):
        found = []
        for it in obj:
            if not isinstance(it, dict):
                continue
            title, slug = it.get("title"), it.get("slug")
            date = next(
                (d for d in (parse_date(it.get(k)) for k in DATE_KEYS) if d), None
            )
            if (
                isinstance(title, str)
                and title.strip()
                and isinstance(slug, str)
                and slug.strip()
                and date
            ):
                found.append((date, it))
        if len(found) >= 3:
            return found
        children = obj
    elif isinstance(obj, dict):
        children = obj.values()
    else:
        return None
    for child in children:
        result = find_news_list(child)
        if result:
            return result
    return None


def from_json_list(url, html):
    """Список новостей в __NEXT_DATA__ (как у ea.com). Не найден -> None.

    Ссылка на новость строится как <адрес страницы>/<slug>.
    """
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL)
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return None
    found = find_news_list(data)
    if not found:
        return None

    # Отбрасываем query/fragment, чтобы не получить /news?page=1/slug
    base = url.split("?")[0].split("#")[0].rstrip("/")
    candidates = [
        (
            date,
            f"{base}/{item['slug'].strip('/')}",
            plain(item["title"]),
            plain(item.get("summary")),
        )
        for date, item in sorted(found, key=lambda f: f[0], reverse=True)
    ]
    return first_open(candidates)


def from_time_cards(url, html):
    """Карточки: ссылка + <time datetime> + заголовок (как у swgoh.gg). Не найдены -> None.

    Ссылка карточки должна лежать внутри адреса страницы (/news/ -> /news/<slug>/),
    карточек нужно не меньше 3.
    """
    page = urlparse(url)
    base = page.path.rstrip("/") + "/"
    cards = {}  # ссылка -> (дата, заголовок)
    for m in re.finditer(r'<time[^>]*datetime="([^"]+)"', html):
        date = parse_date(m.group(1))
        if not date:
            continue
        # Ближайшая ссылка перед <time>
        hrefs = re.findall(
            r'href="([^"]+)"', html[max(0, m.start() - 3000) : m.start()]
        )
        if not hrefs:
            continue
        link = urljoin(url, hrefs[-1].strip()).split("#")[0]
        p = urlparse(link)
        if p.netloc != page.netloc or not p.path.startswith(base) or p.path == base:
            continue  # ссылка ведёт не внутрь списка: это не карточка
        # Ближайший заголовок после <time>
        h = re.search(
            r"<h[1-6][^>]*>(.*?)</h[1-6]>", html[m.end() : m.end() + 2000], re.DOTALL
        )
        title = plain(h.group(1)) if h else ""
        if not title:
            continue
        if link not in cards or date > cards[link][0]:
            cards[link] = (date, title)
    if len(cards) < 3:
        return None
    ordered = sorted(cards.items(), key=lambda c: c[1][0], reverse=True)
    return first_open([(date, link, title, "") for link, (date, title) in ordered])


def from_article(url):
    """Обычная статья: скачивает и вырезает основной текст. Дата не проверяется.

    Использует download() с браузерными заголовками, иначе часть сайтов
    отдаёт 403 (trafilatura.fetch_url ходит без этих заголовков).
    """
    try:
        html = download(url)
    except Exception as e:
        raise RuntimeError(f"страница не скачалась: {e}")
    # Markdown сохраняет заголовки, списки, таблицы и ссылки
    text = article_text(html)
    if not text:
        raise RuntimeError("текст не найден")  # например, сайт строится на JavaScript
    return {"date": None, "url": url, "text": text}


FEED_TYPES = ("application/rss+xml", "application/atom+xml")


def is_home(url):
    return urlparse(url).path.strip("/") == ""


def find_feed_links(url, html):
    """Адреса лент из <link rel="alternate">; ленты комментариев пропускаются."""
    found = []
    for tag in re.findall(r"<link\b[^>]*>", html, re.IGNORECASE):
        # rel — список токенов через пробел, поэтому проверяем вхождение слова
        rel = re.search(r"""rel=["']([^"']*)["']""", tag, re.IGNORECASE)
        if not rel or "alternate" not in rel.group(1).lower().split():
            continue
        kind = re.search(r"""type=["']([^"']+)["']""", tag, re.IGNORECASE)
        href = re.search(r"""href=["']([^"']+)["']""", tag, re.IGNORECASE)
        if not kind or not href or kind.group(1).lower() not in FEED_TYPES:
            continue
        title = re.search(r"""title=["']([^"']*)["']""", tag, re.IGNORECASE)
        link = urljoin(url, htmllib.unescape(href.group(1)))
        label = (link + " " + (title.group(1) if title else "")).lower()
        if "comment" in label or "коммент" in label:
            continue
        found.append(link)
    return found


def from_home_feed(url):
    """Главная без разбираемого списка: берём ленту, объявленную в HTML."""
    feeds = find_feed_links(url, download(url))
    if not feeds:
        raise RuntimeError(
            "у главной страницы нет списка новостей и ленты, "
            "укажите адрес страницы с новостями"
        )
    post = from_rss(feeds[0], download(feeds[0]))
    if post is None:
        raise RuntimeError(f"лента {feeds[0]} не читается")
    return post


def fetch_post(url):
    """Определяет тип ссылки и возвращает пост. Ошибки -> исключение."""
    if is_telegram(url):
        return from_telegram(url)
    # Известные сайты: только их алгоритм, без запасных вариантов
    structure = pick_structure(url)
    if structure:
        post = structure(url, download(url))
        if not post:
            raise RuntimeError("не удалось найти новости на странице")
        return post
    # Незнакомый сайт: лента, затем список новостей, затем карточки
    try:
        html = download(url)
    except Exception:
        html = None  # сайт не ответил: пусть решает ветка статьи
    if html:
        # Одна ветка может упасть (например, RSS-лента нашлась, но свежая
        # запись не открылась) — это не повод не пробовать остальные.
        for fn in (from_rss, from_json_list, from_time_cards):
            try:
                post = fn(url, html)
            except Exception as e:
                print(
                    f"[parser] ветка {fn.__name__} не сработала: {e}", file=sys.stderr
                )
                continue
            if post:
                return post
        # Главная без списка: лента из <link rel="alternate">
        if is_home(url):
            return from_home_feed(url)
    return from_article(url)


# ------------------------------------------------------------- главная


def parser(urls):
    """Принимает список URL, берёт посты, сохраняет текст в output/sources_<id>.md.

    Возвращает путь к файлу.
    Ошибки входа (не список, пустой список, не строки) -> ValueError.
    Ошибки сети (не получилось ни с одним источником) -> RuntimeError.
    Есть источники, но все устарели (старше MAX_AGE_HOURS) -> NoFreshPost.
    """
    # --- 1. Проверка входных данных ---
    if not isinstance(urls, (list, tuple)):
        raise ValueError("urls: нужен список строк")
    if not urls:
        raise ValueError("urls: список не должен быть пустым")
    if not all(isinstance(u, str) and u.strip() for u in urls):
        raise ValueError("urls: все элементы должны быть непустыми строками")

    # --- 2. Получение постов ---
    blocks = []
    stale = 0  # сколько источников отсеяно по возрасту
    now = datetime.now(UTC)
    for url in urls:
        try:
            post = fetch_post(url)
            if not post["text"] or not post["text"].strip():
                raise RuntimeError("текст не найден")
        except Exception as e:
            # Один плохой источник не должен ломать остальные: пропускаем с предупреждением
            print(
                f"[parser] пропущено: {url} ({type(e).__name__}: {e})", file=sys.stderr
            )
            continue
        # Дата есть -> проверяем возраст (отрицательный возраст = пост только что вышел).
        # Даты нет (статья) -> берём без проверки.
        if post["date"] is not None:
            age = (now - post["date"]).total_seconds() / 3600
            if age > MAX_AGE_HOURS:
                stale += 1
                print(f"[parser] устарело: {url} ({age:.1f} ч)", file=sys.stderr)
                continue
        # Нумерация идёт по принятым источникам. ИИ берёт номера из этого заголовка.
        blocks.append(
            f"=== Источник {len(blocks) + 1}: {post['url']} ===\n\n{post['text'].strip()}"
        )

    if not blocks:
        if stale:
            raise NoFreshPost(f"нет свежих постов (старше {MAX_AGE_HOURS} ч)")
        raise RuntimeError("ни один источник не удалось прочитать")

    # --- 3. Сохранение результата ---
    OUTPUT_DIR.mkdir(exist_ok=True)
    # Уникальное имя, чтобы параллельные вызовы не перезаписывали друг друга
    out = OUTPUT_DIR / f"sources_{uuid4().hex[:8]}.md"
    out.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return str(out)
