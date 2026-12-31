"""O que se pergunta ao Windows. Fora do `reco.py` porque ele não cresce (`tools/tamanho.json`)."""
import ctypes


def idioma_do_sistema() -> str:
    """Best-effort: 'pt' or 'pl' if the system UI/locale is Portuguese or Polish, else 'en'."""
    try:
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return {0x16: "pt", 0x15: "pl"}.get(lcid & 0x3ff, "en")  # LANG_PORTUGUESE, LANG_POLISH
    except Exception:
        pass
    try:
        import locale
        loc = (locale.getlocale()[0] or "").lower()
        if loc.startswith(("pt", "portug")):
            return "pt"
        if loc.startswith(("pl", "polish")):
            return "pl"
    except Exception:
        pass
    return "en"
