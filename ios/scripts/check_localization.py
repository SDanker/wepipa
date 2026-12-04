#!/usr/bin/env python3
"""Verifica que toda clave de texto usada en el código Swift exista en es y en en (y que ambos idiomas coincidan)."""
import glob, re, sys, os
root = os.path.join(os.path.dirname(__file__), "..")
ns = r"(?:common|tab|home|send|transfers|detail|activity|profile|settings|server|login|receive|admin|notif|error|status|dl|share|widget|live|lock|update)"
pat = re.compile(r'"(' + ns + r'(?:\.[a-z0-9_]+)+)"')
IGNORE = {"lock.fill", "lock.open.fill", "lock.shield", "server.rack", "widget.snapshot.v1"}  # símbolos SF / claves de UserDefaults
used = set()
for f in glob.glob(os.path.join(root, "**/*.swift"), recursive=True):
    used |= {m.group(1) for m in pat.finditer(open(f).read())}
used -= IGNORE
# claves construidas dinámicamente
used |= {"status." + s for s in "active uploading expired deleted cancelled abandoned blocked preparing queued paused waitingForNetwork completing done failed downloading".split()}
used |= {"activity.event." + s for s in "transfer_created transfer_downloaded transfer_expiring transfer_expired transfer_received transfer_failed transfer_deleted storage_level storage_unavailable worker_failure server_error".split()}
used |= {"settings.notif." + s for s in "complete error downloaded expiring expired received admin".split()}
used |= {"receive.error." + s for s in "expired deleted limit not_found network generic".split()}
def load(lang):
    p = os.path.join(root, f"TransferApp/Resources/{lang}.lproj/Localizable.strings")
    return set(re.findall(r'^"([^"]+)"\s*=', open(p).read(), re.M))
es, en = load("es"), load("en")
bad = False
for name, s in (("es", es), ("en", en)):
    missing = sorted(used - s)
    if missing: bad = True; print(f"[{name}] faltan:", *missing, sep="\n  ")
if es ^ en: bad = True; print("es/en difieren:", sorted(es ^ en))
unused = sorted((es | en) - used)
if unused: print("(aviso) claves sin uso:", *unused, sep="\n  ")
print("OK: %d claves usadas, es=%d en=%d" % (len(used), len(es), len(en)) if not bad else "FALLÓ")
sys.exit(1 if bad else 0)
