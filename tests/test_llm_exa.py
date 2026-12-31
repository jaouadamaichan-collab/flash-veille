from types import SimpleNamespace

import pytest

from flash import exa, llm


def test_urls_trouvees_a_toute_profondeur():
    contenu = [{"type": "web_search_tool_result", "content": [{"url": "https://a.fr/1"}, {"url": "https://b.fr/2"}]},
               {"type": "code_execution_tool_result", "content": {"nested": [{"type": "web_fetch_result", "url": "https://c.fr/3.pdf"}]}}]
    assert llm.urls_dans(contenu) == {"https://a.fr/1", "https://b.fr/2", "https://c.fr/3.pdf"}


def test_extraire_json():
    assert llm.extraire_json('Voilà.\n```json\n{"a": 1}\n```\nPuis\n```json\n{"a": 2}\n```') == {"a": 2}
    assert llm.extraire_json('texte {"b": [1, 2]} fin') == {"b": [1, 2]}
    with pytest.raises(ValueError):
        llm.extraire_json("rien")


def test_cout_et_budget():
    c = llm.Compteur(budget=1.0)
    c.ajouter("claude-opus-5-5", {"input_tokens": 100_000, "output_tokens": 10_000, "server_tool_use": {"web_search_requests": 10}})
    assert c.cout == pytest.approx(0.5 + 0.25 + 0.1)
    c.ajouter("claude-sonnet-5-5", {"input_tokens": 100_000, "output_tokens": 0})
    with pytest.raises(llm.BudgetDepasse):
        c.verifier()


class FauxClient:
    """Renvoie pause_turn une fois, puis end_turn."""

    def __init__(self):
        self.appels = []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kw):
        self.appels.append(kw)
        usage = SimpleNamespace(model_dump=lambda: {"input_tokens": 10, "output_tokens": 5})
        if len(self.appels) == 1:
            bloc = SimpleNamespace(model_dump=lambda **_: {"type": "web_search_tool_result", "content": [{"url": "https://vu.fr/a"}]})
            return SimpleNamespace(content=[bloc], stop_reason="pause_turn", usage=usage)
        texte = SimpleNamespace(model_dump=lambda **_: {"type": "text", "text": '```json\n{"ok": true}\n```',
                                                         "citations": [{"url": "https://cite.fr/b"}]})
        return SimpleNamespace(content=[texte], stop_reason="end_turn", usage=usage)


def test_boucle_pause_turn():
    client = FauxClient()
    claude = llm.Claude("x", llm.Compteur(budget=5), client=client)
    texte, urls = claude.appeler("claude-sonnet-5-5", "sys", "msg", outils=[{"type": "web_search_20260318", "name": "web_search"}])
    assert llm.extraire_json(texte) == {"ok": True}
    assert urls == {"https://vu.fr/a", "https://cite.fr/b"}
    assert len(client.appels) == 2
    assert client.appels[1]["messages"][-1]["role"] == "assistant"


def test_requetes_exa():
    theme = {"nom": "Injection de gaz verts", "mots_cles_en": ["biomethane grid injection", "reverse flow"],
             "mots_cles_fr": ["rebours"], "acteurs_suivis": ["GRDF", "Italgas"]}
    r = exa.construire_requetes(theme, 3)
    assert len(r) == 3 and r[0].startswith("gas") and r[1].startswith("actualité")


def test_exa_appel_et_echecs():
    import requests

    class Session:
        def __init__(self):
            self.corps = []

        def post(self, url, json, headers, timeout):
            self.corps.append(json)
            if "reverse" in json["query"]:
                raise requests.ConnectionError()
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"results": [
                {"title": "T", "url": "https://grdf.fr/x", "publishedDate": "2027-01-05T00:00:00Z", "highlights": ["h"]}]})

    from datetime import date

    s = Session()
    client = exa.Exa("cle", session=s)
    theme = {"nom": "n", "mots_cles_en": ["biomethane", "reverse flow"], "mots_cles_fr": [], "acteurs_suivis": []}
    res, pb = exa.collecter(client, theme, date(2026, 12, 30), date(2027, 1, 12), 5, ["exclu.fr"])
    assert res == [{"titre": "T", "url": "https://grdf.fr/x", "date": "2027-01-05", "extraits": ["h"]}]
    assert len(pb) == 1 and client.cout == pytest.approx(0.007)  # la requête en échec n'est pas comptée
    assert s.corps[0]["endPublishedDate"].startswith("2027-01-13") and s.corps[0]["excludeDomains"] == ["exclu.fr"]
