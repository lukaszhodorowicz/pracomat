"""Jeden obrót kolejki scaleń: prowadzi najstarsze niezakończone zgłoszenie od testów do scalenia i zlecenia wydania."""

from __future__ import annotations

from potok.kolejka_gh import BladPrzejsciowy, Gh
from potok.kolejka_magazyn import LIMIT_PROB, Magazyn


def obrot(magazyn: Magazyn, wykonaj) -> None:
    """Najpierw zaległe zlecenie wydania, potem jeden krok najstarszego zgłoszenia w stanie niekońcowym."""
    zalegle = magazyn.czekajace_na_wydanie()
    if zalegle and not _zlec_wydanie(magazyn, Gh(wykonaj, zalegle["repo"]), zalegle):
        return  # GitHub nie odpowiada; reszta poczeka do następnego obrotu
    z = magazyn.najstarsze_w_toku()
    if not z:
        return
    gh = Gh(wykonaj, z["repo"])
    try:
        _obsluz(magazyn, gh, z)
    except BladPrzejsciowy as e:
        z = magazyn.wiersz(z["id"])
        proby = z["attempts"] + 1
        if proby >= LIMIT_PROB:
            magazyn.zapisz(
                z,
                state="INFRA",
                attempts=proby,
                reason=f"{proby} błędów GitHuba z rzędu; ostatni: {e}",
            )
        else:
            magazyn.zapisz(z, attempts=proby)
        return
    if z["state"] == "MERGED":
        _zlec_wydanie(magazyn, gh, z)
    elif z["attempts"]:
        magazyn.zapisz(z, attempts=0)


def _zlec_wydanie(magazyn: Magazyn, gh: Gh, z: dict) -> bool:
    """Zleca wydanie commita scalenia; znacznik `release_requested` dopiero po udanym zleceniu. Stan zostaje MERGED."""
    try:
        gh.zlec_wydanie(z["merge_commit"])
    except BladPrzejsciowy as e:
        proby = z["attempts"] + 1
        koniec = (
            f"; koniec prób, zleć wydanie commita {z['merge_commit']} ręcznie"
            if proby >= LIMIT_PROB
            else ""
        )
        magazyn.zapisz(
            z,
            attempts=proby,
            reason=f"wydanie nie zlecone (próba {proby}): {e}{koniec}",
        )
        return False
    magazyn.zapisz(z, release_requested=1, attempts=0, reason="")
    return True


def _obsluz(magazyn: Magazyn, gh: Gh, z: dict) -> None:
    nr = z["pr"]
    widok = gh.pr(nr)
    przyjeta = z["updated_head"] or z["head"]
    if widok["state"] == "MERGED":
        _po_scaleniu(magazyn, z, widok, przyjeta)
        return
    if widok["state"] != "OPEN":
        magazyn.zapisz(
            z,
            state="BLOCKED",
            reason=f"PR {nr} nie jest otwarty (stan {widok['state']})",
        )
        return
    if widok.get("isDraft"):
        magazyn.zapisz(z, state="BLOCKED", reason=f"PR {nr} jest szkicem")
        return
    if widok.get("baseRefName") != "main":
        magazyn.zapisz(
            z,
            state="BLOCKED",
            reason=f"PR {nr} nie idzie do main, tylko do {widok.get('baseRefName')}",
        )
        return
    glowa = widok["headRefOid"]
    if glowa != przyjeta:
        if z["update_from"] != przyjeta:
            magazyn.zapisz(
                z,
                state="CANCELLED",
                reason=f"głowa PR to {glowa}, a zgłoszona (przyjęta) to {przyjeta}",
            )
            return
        if not _przyjmij_aktualizacje(magazyn, gh, z, glowa, przyjeta):
            return
        przyjeta = glowa
    elif z["update_from"] == przyjeta and not z["attempts"]:
        # Aktualizacja zlecona, głowa jeszcze stara. Gdy poprzedni obrót skończył się błędem (`attempts` > 0),
        # nie wiemy, czy GitHub przyjął polecenie: idziemy dalej i zlecamy aktualizację ponownie.
        magazyn.zapisz(
            z, state="VERIFYING", reason="czekam, aż GitHub zaktualizuje gałąź"
        )
        return
    testy = gh.testy(przyjeta)
    if testy == "czerwone":
        magazyn.zapisz(z, state="FAIL", reason=f"testy czerwone na {przyjeta}")
        return
    if testy != "zielone":
        magazyn.zapisz(
            z, state="VERIFYING", reason=f"czekam na testy głowy {przyjeta} ({testy})"
        )
        return
    czubek = gh.czubek_main()
    if not gh.aktualna(czubek, przyjeta):
        _aktualizuj(magazyn, gh, z, przyjeta, czubek)
        return
    _scal(magazyn, gh, z, przyjeta)


def _aktualizuj(magazyn: Magazyn, gh: Gh, z: dict, przyjeta: str, czubek: str) -> None:
    """Prosi o aktualizację gałęzi; zamiar (od której głowy, z jakim czubkiem main) zapisany przed wywołaniem.

    Zamiar zostaje także wtedy, gdy polecenie zwróci błąd: odpowiedź mogła zginąć po wykonanej aktualizacji.
    Następny obrót czyta głowę PR: zmieniona przechodzi zwykłą kontrolę rodziców, niezmieniona to ponowienie.
    """
    magazyn.zapisz(z, update_from=przyjeta, update_main=czubek)
    gh.aktualizuj_galaz(z["pr"], przyjeta)
    magazyn.zapisz(
        z, state="VERIFYING", reason=f"gałąź za main ({czubek}); zlecona aktualizacja"
    )


def _przyjmij_aktualizacje(
    magazyn: Magazyn, gh: Gh, z: dict, glowa: str, przyjeta: str
) -> bool:
    """Nowa głowa przechodzi tylko jako scalenie o dwóch rodzicach: poprzednio przyjęta głowa i czubek main."""
    rodzice = gh.rodzice(glowa)
    drugi = [r for r in rodzice if r != przyjeta]
    if (
        len(rodzice) == 2
        and len(drugi) == 1
        and (drugi[0] == z["update_main"] or drugi[0] == gh.czubek_main())
    ):
        magazyn.zapisz(z, updated_head=glowa, update_from=None, update_main=None)
        return True
    powod = f"po aktualizacji głowa {glowa} nie jest scaleniem {przyjeta} z czubkiem main (rodzice: {rodzice})"
    magazyn.zapisz(z, state="BLOCKED", reason=powod)
    return False


def _scal(magazyn: Magazyn, gh: Gh, z: dict, przyjeta: str) -> None:
    """Jedno `gh pr merge` na obrót; o wyniku rozstrzyga odczyt PR, nie kod polecenia."""
    magazyn.zapisz(z, state="MERGING", reason="")
    udane, blad = gh.scal(z["pr"], przyjeta)
    widok = gh.pr(z["pr"])
    if widok["state"] == "MERGED":
        _po_scaleniu(magazyn, z, widok, przyjeta)
        return
    if udane:
        magazyn.zapisz(z, reason="scalenie zlecone, GitHub jeszcze go nie pokazuje")
        return
    proby = z["merge_attempts"] + 1
    if proby >= LIMIT_PROB:
        magazyn.zapisz(
            z,
            state="BLOCKED",
            merge_attempts=proby,
            reason=f"GitHub {proby} razy odmówił scalenia: {blad}",
        )
    else:
        magazyn.zapisz(
            z, merge_attempts=proby, reason=f"scalenie nieudane (próba {proby}): {blad}"
        )


def _po_scaleniu(magazyn: Magazyn, z: dict, widok: dict, przyjeta: str) -> None:
    """PR jest scalony: MERGED tylko wtedy, gdy scalała kolejka i weszła przyjęta głowa; inaczej BLOCKED."""
    if z["state"] != "MERGING" or widok["headRefOid"] != przyjeta:
        magazyn.zapisz(
            z,
            state="BLOCKED",
            reason=f"PR {z['pr']} scalony poza kolejką; wydania nie zlecam",
        )
        return
    commit = (widok.get("mergeCommit") or {}).get("oid")
    if commit:
        magazyn.zapisz(z, state="MERGED", merge_commit=commit, attempts=0, reason="")
