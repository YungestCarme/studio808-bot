"""Finti oggetti Discord per provare il bot senza collegarsi a Discord."""

import itertools
from datetime import datetime, timezone
from types import SimpleNamespace

import discord

_ids = itertools.count(1000)


class _Risposta:
    def __init__(self, status):
        self.status = status
        self.reason = "test"


def non_trovato():
    return discord.NotFound(_Risposta(404), "non trovato")


def vietato():
    return discord.Forbidden(_Risposta(403), "vietato")


class FakeUser:
    def __init__(self, id, nome="utente", bot=False, staff=False, ruoli=()):
        self.id = id
        self.bot = bot
        self.display_name = nome
        self.display_avatar = SimpleNamespace(url=f"https://cdn.example.com/{id}.png")
        self.mention = f"<@{id}>"
        self.guild_permissions = discord.Permissions(manage_messages=staff)
        self.roles = [SimpleNamespace(name=r) for r in ruoli]


class FakeAttachment:
    def __init__(self, filename="beat.mp3", content_type="audio/mpeg", size=1000):
        self.filename = filename
        self.content_type = content_type
        self.size = size

    async def to_file(self):
        return f"FILE:{self.filename}"


class FakeReaction:
    def __init__(self, emoji, utenti):
        self.emoji = emoji
        self._utenti = list(utenti)

    @property
    def count(self):
        return len(self._utenti)

    def users(self):
        async def gen():
            for u in self._utenti:
                yield u

        return gen()


class FakeThread:
    pass


class FakeMessage:
    def __init__(self, canale, content=None, embed=None, file=None, allowed_mentions=None, view=None):
        self.id = next(_ids)
        self.channel = canale
        self.content = content
        self.embed = embed
        self.file = file
        self.view = view
        self.allowed_mentions = allowed_mentions
        self.reactions = []
        self.threads = []
        self.jump_url = f"https://discord.com/channels/{canale.guild_id}/{canale.id}/{self.id}"
        self.author = getattr(canale, "bot_user", None)
        self.created_at = datetime.now(timezone.utc)
        self.type = discord.MessageType.default
        self.blocca_risposta = False
        self.risposte = []

    async def reply(self, content=None, embed=None, mention_author=None, allowed_mentions=None, **kw):
        if self.blocca_risposta:
            raise non_trovato()
        nuovo = await self.channel.send(content=content, embed=embed, allowed_mentions=allowed_mentions)
        nuovo.in_risposta_a = self
        nuovo.mention_author = mention_author
        self.risposte.append(nuovo)
        return nuovo

    async def add_reaction(self, emoji):
        if self.channel.blocca_reazioni:
            raise vietato()
        self.reactions.append(FakeReaction(emoji, [self.channel.bot_user]))

    async def edit(self, embed=None, **kw):
        if embed is not None:
            self.embed = embed
        if "view" in kw:
            self.view = kw["view"]

    async def create_thread(self, name, auto_archive_duration=None):
        if self.channel.blocca_thread:
            raise vietato()
        self.threads.append(name)
        return FakeThread()

    def metti_voti(self, emoji, utenti):
        self.reactions = [r for r in self.reactions if r.emoji != emoji]
        self.reactions.append(FakeReaction(emoji, utenti))


class _Parziale:
    def __init__(self, canale, id):
        self.canale, self.id = canale, id

    async def delete(self):
        if self.id not in self.canale.messages:
            raise non_trovato()
        del self.canale.messages[self.id]

    async def edit(self, **kw):
        if self.id not in self.canale.messages:
            raise non_trovato()
        await self.canale.messages[self.id].edit(**kw)


class FakeChannel:
    def __init__(self, nome, guild_id=1, bot_user=None, permessi=None):
        self.id = next(_ids)
        self.name = nome
        self.guild_id = guild_id
        self.mention = f"<#{self.id}>"
        self.messages = {}
        self.sent = []
        self.bot_user = bot_user or FakeUser(999, "bot", bot=True)
        self.permessi = permessi if permessi is not None else discord.Permissions.all()
        self.blocca_reazioni = False
        self.blocca_thread = False
        self.blocca_invio = False
        self.guild = None

    def permissions_for(self, membro):
        return self.permessi

    async def send(self, content=None, embed=None, file=None, allowed_mentions=None, view=None):
        if self.blocca_invio:
            raise vietato()
        msg = FakeMessage(self, content, embed, file, allowed_mentions, view)
        self.messages[msg.id] = msg
        self.sent.append(msg)
        return msg

    async def fetch_message(self, id):
        if id not in self.messages:
            raise non_trovato()
        return self.messages[id]

    def get_partial_message(self, id):
        return _Parziale(self, id)

    def history(self, limit=100, **kw):
        """I messaggi dal più nuovo al più vecchio, come fa Discord."""

        async def gen():
            for m in sorted(self.messages.values(), key=lambda m: m.created_at, reverse=True)[:limit]:
                yield m

        return gen()


class FakeTag:
    """Un'etichetta di un forum."""

    def __init__(self, nome, moderata=False):
        self.id = next(_ids)
        self.name = nome
        self.moderated = moderata


class FakeForum:
    """Un forum: non si scrive con send(), ogni messaggio è un nuovo post (create_thread)."""

    def __init__(self, nome, guild_id=1, bot_user=None, permessi=None, etichette=(), obbligo=False):
        self.id = next(_ids)
        self.name = nome
        self.type = discord.ChannelType.forum
        self.guild_id = guild_id
        self.mention = f"<#{self.id}>"
        self.bot_user = bot_user or FakeUser(999, "bot", bot=True)
        self.permessi = permessi if permessi is not None else discord.Permissions.all()
        self.available_tags = list(etichette)
        self.flags = SimpleNamespace(require_tag=obbligo)
        self.posts = []
        self.blocca_invio = False
        self.blocca_reazioni = False
        self.blocca_thread = False
        self.guild = None

    def permissions_for(self, membro):
        return self.permessi

    async def create_thread(self, *, name, embed=None, applied_tags=None, **kw):
        if self.blocca_invio:
            raise vietato()
        messaggio = FakeMessage(self, embed=embed)
        discussione = SimpleNamespace(
            id=messaggio.id,
            name=name,
            applied_tags=list(applied_tags or []),
            jump_url=f"https://discord.com/channels/{self.guild_id}/{messaggio.id}",
        )
        post = SimpleNamespace(thread=discussione, message=messaggio)
        self.posts.append(post)
        return post


class FakeGuild:
    def __init__(self, canali, id=1, nome="Studio 808", me=None):
        self.id = id
        self.name = nome
        tutti = list(canali)
        self.text_channels = [c for c in tutti if getattr(c, "type", None) != discord.ChannelType.forum]
        self.forums = [c for c in tutti if getattr(c, "type", None) == discord.ChannelType.forum]
        for c in tutti:
            c.guild = self
        self.default_role = SimpleNamespace(name="@everyone")
        self.me = me or FakeUser(999, "bot", bot=True)
        self.filesize_limit = 10 * 1024 * 1024
        self.eventi = []
        self.errore_eventi = None

    async def fetch_scheduled_events(self):
        if self.errore_eventi is not None:
            raise self.errore_eventi
        return list(self.eventi)


class FakeResponse:
    def __init__(self):
        self._fatto = False
        self.inviati = []
        self.modifiche = []
        self.modal = None

    def is_done(self):
        return self._fatto

    async def defer(self, ephemeral=False, thinking=False):
        self._fatto = True

    async def send_message(self, content=None, embed=None, ephemeral=False, **kw):
        self._fatto = True
        self.inviati.append({"content": content, "embed": embed, "ephemeral": ephemeral})

    async def send_modal(self, modal):
        self._fatto = True
        self.modal = modal

    async def edit_message(self, embed=None, view=None, **kw):
        self._fatto = True
        self.modifiche.append({"embed": embed, "view": view})


class FakeFollowup:
    def __init__(self):
        self.inviati = []

    async def send(self, content=None, embed=None, ephemeral=False, **kw):
        self.inviati.append({"content": content, "embed": embed, "ephemeral": ephemeral})


class FakeInteraction:
    def __init__(self, utente, guild, canale=None, client=None, messaggio=None):
        self.user = utente
        self.guild = guild
        self.guild_id = guild.id
        self.channel = canale
        self.client = client
        self.message = messaggio
        self.response = FakeResponse()
        self.followup = FakeFollowup()
        self.command = None

    def messaggi(self):
        """Tutto quello che l'utente ha visto come testo."""
        tutti = self.response.inviati + self.followup.inviati
        return [m["content"] for m in tutti if m["content"]]

    def ultimo_testo(self):
        m = self.messaggi()
        return m[-1] if m else None


class FakeBot:
    def __init__(self, db, canali=(), guilds=()):
        self.db = db
        self.guilds = list(guilds)
        self.viste = []
        self._canali = {c.id: c for c in canali}

    def add_view(self, view):
        self.viste.append(view)

    def get_channel(self, id):
        return self._canali.get(id)

    async def fetch_channel(self, id):
        c = self._canali.get(id)
        if c is None:
            raise non_trovato()
        return c

    async def wait_until_ready(self):
        return None


class FakeEvent:
    """Un evento programmato del server."""

    def __init__(self, nome, inizio, stato=None, canale=None, luogo=None, id=None):
        self.id = id or next(_ids)
        self.name = nome
        self.start_time = inizio
        self.status = stato if stato is not None else discord.EventStatus.scheduled
        self.channel = canale
        self.location = luogo
        self.url = f"https://discord.com/events/1/{self.id}"
