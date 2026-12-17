from types import SimpleNamespace

from studio808.logic import (
    contiene_invito,
    decimale,
    durata_leggibile,
    e_audio,
    escapa_markdown,
    graduatoria,
    link_messaggio,
    normalizza,
    trova_canale,
    tronca,
    valida_post_instagram,
    valida_url,
)


def canali(*nomi):
    return [SimpleNamespace(name=n) for n in nomi]


def test_normalizza_ignora_emoji_e_trattini():
    assert normalizza("🥁・Beat-Battle") == "beatbattle"
    assert normalizza("┃presentazioni") == "presentazioni"


def test_trova_canale_con_e_senza_emoji():
    elenco = canali("chat-generale", "🥁・beat-battle", "nuove-uscite")
    assert trova_canale(elenco, "beat-battle").name == "🥁・beat-battle"
    assert trova_canale(elenco, "nuove-uscite").name == "nuove-uscite"
    assert trova_canale(elenco, "inesistente") is None
    assert trova_canale(elenco, "") is None


def test_trova_canale_preferisce_il_nome_esatto():
    elenco = canali("cerco-cantante-extra", "cerco-cantante")
    assert trova_canale(elenco, "cerco-cantante").name == "cerco-cantante"


def test_url_validi():
    assert valida_url("https://soundcloud.com/utente/beat") == "https://soundcloud.com/utente/beat"
    assert valida_url("  http://youtu.be/abc  ") == "http://youtu.be/abc"
    assert valida_url("<https://example.com/x>") == "https://example.com/x"


def test_url_non_validi():
    for brutto in (None, "", "soundcloud.com/x", "ftp://example.com/x", "https://localhost/x", "https://a.com/ x", "javascript:alert(1)", "https://", "http://[", "https://" + "a" * 400 + ".com"):
        assert valida_url(brutto) is None, brutto


def test_inviti_discord():
    assert contiene_invito("passa su discord.gg/abc123")
    assert contiene_invito("https://discord.com/invite/xyz")
    assert contiene_invito("DISCORDAPP.COM/invite/xyz")
    assert not contiene_invito("il mio beat su soundcloud", None, "")


def test_file_audio():
    assert e_audio("beat.mp3", None)
    assert e_audio("beat.WAV", "application/octet-stream")
    assert e_audio("x", "audio/mpeg")
    assert not e_audio("foto.png", "image/png")
    assert not e_audio(None, None)
    assert not e_audio("progetto.flp", None)


def test_tronca():
    assert tronca("ciao", 10) == "ciao"
    assert tronca("a" * 20, 10) == "a" * 9 + "…"
    assert len(tronca("a" * 20, 10)) == 10
    assert tronca(None, 5) == ""


def test_graduatoria_con_pareggi():
    voti = {10: 5, 20: 5, 30: 3, 40: 0}
    assert graduatoria(voti) == [(10, 5, 1), (20, 5, 1), (30, 3, 3), (40, 0, 4)]


def test_graduatoria_mantiene_ordine_di_arrivo_a_pari_voti():
    voti = {7: 2, 3: 2, 9: 2}
    assert [u for u, _, _ in graduatoria(voti)] == [7, 3, 9]


def test_graduatoria_vuota():
    assert graduatoria({}) == []


def test_formati():
    assert decimale(428.571) == "428,6"
    assert decimale(2, 2) == "2,00"
    assert link_messaggio(1, 2, 3) == "https://discord.com/channels/1/2/3"
    assert durata_leggibile(1) == "1 secondo"
    assert durata_leggibile(45) == "45 secondi"
    assert durata_leggibile(120) == "2 minuti"
    assert durata_leggibile(3600) == "1 ora"
    assert durata_leggibile(3900) == "1 ora e 5 minuti"


def test_escapa_markdown():
    assert escapa_markdown("Il *mio* beat") == "Il \\*mio\\* beat"
    assert escapa_markdown("[clicca](https://x.it)") == "\\[clicca\\]\\(https://x.it\\)"
    assert escapa_markdown("<@123> e <#456>") == "\\<@123\\> e \\<\\#456\\>"
    assert escapa_markdown("# titolo > citazione") == "\\# titolo \\> citazione"
    assert escapa_markdown(None) == "" and escapa_markdown("normale") == "normale"


def test_post_instagram_validi():
    pulito_p = "https://www.instagram.com/p/DEabc12XYZ_/"
    for ok in (
        "https://www.instagram.com/p/DEabc12XYZ_/",
        "https://www.instagram.com/p/DEabc12XYZ_",
        "https://instagram.com/p/DEabc12XYZ_/?igsh=MTIzNDU2Nzg5",
        "  <https://www.instagram.com/p/DEabc12XYZ_/?utm_source=ig_web_copy_link>  ",
        "https://m.instagram.com/p/DEabc12XYZ_/",
        "https://WWW.Instagram.com/p/DEabc12XYZ_/#commenti",
        "https://www.instagram.com/studio808.community/p/DEabc12XYZ_/",
    ):
        assert valida_post_instagram(ok) == pulito_p, ok
    assert valida_post_instagram("https://www.instagram.com/reel/CxYz123abcd/") == "https://www.instagram.com/reel/CxYz123abcd/"
    assert valida_post_instagram("https://www.instagram.com/reels/CxYz123abcd/?igsh=x") == "https://www.instagram.com/reel/CxYz123abcd/"
    assert valida_post_instagram("https://www.instagram.com/studio808.community/reel/CxYz123abcd/") == "https://www.instagram.com/reel/CxYz123abcd/"
    assert valida_post_instagram("https://www.instagram.com/tv/Abcde12345/") == "https://www.instagram.com/tv/Abcde12345/"
    # i link «Condividi» hanno un codice che non è quello del post: restano com'è, senza il tracciamento
    assert valida_post_instagram("https://www.instagram.com/share/reel/BAbCdEfGhIj/?igsh=abc") == "https://www.instagram.com/share/reel/BAbCdEfGhIj/"
    assert valida_post_instagram("https://www.instagram.com/share/p/BAbCdEfGhIj") == "https://www.instagram.com/share/p/BAbCdEfGhIj/"


def test_post_instagram_non_validi():
    for brutto in (
        None, "", "   ", "instagram.com/p/DEabc12XYZ_/", "http://www.instagram.com/p/DEabc12XYZ_/",
        "https://www.instagram.com/studio808.community/",  # profilo
        "https://www.instagram.com/",
        "https://www.instagram.com/stories/studio808.community/3456789012345/",
        "https://www.instagram.com/explore/tags/trap/",
        "https://www.instagram.com/p/",
        "https://www.instagram.com/p/ab/",  # codice troppo corto
        "https://www.instagram.com/p/DEabc 12XYZ/",
        "https://www.instagram.com/share/DEabc12XYZ_/",  # share senza il tipo
        "https://www.instagram.com/un nome/p/DEabc12XYZ_/",
        "https://www.instagram.com/nome-con-trattino/p/DEabc12XYZ_/",
        "https://evil.example.com/p/DEabc12XYZ_/",
        "https://instagram.com.evil.example.com/p/DEabc12XYZ_/",
        "https://www.instagram.com@evil.example.com/p/DEabc12XYZ_/",
        "https://utente:pass@www.instagram.com/p/DEabc12XYZ_/",
        "https://www.instagram.com:8443/p/DEabc12XYZ_/",
        "https://www.instagram.com:abc/p/DEabc12XYZ_/",
        "https://notinstagram.com/p/DEabc12XYZ_/",
        "https://www.facebook.com/p/DEabc12XYZ_/",
        "https://www.instagram.com/p/DEabc12XYZ_/ e altro",
    ):
        assert valida_post_instagram(brutto) is None, brutto
