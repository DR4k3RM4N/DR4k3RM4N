"""🐑 Cambia YA las miniaturas de los videos de Cuida Tu Lana que están en YouTube por las del diseño del canal
(logo + nombre de la app + gancho + Lanudo). Dice en pantalla qué hace con cada video.

En el servidor:
  cd /opt/canal/autocanal && sudo -u canal .venv/bin/python despliegue/miniaturas_lana.py            (desde MoneyMan)
  cd /opt/canal/autocanal && sudo -u canal .venv/bin/python despliegue/miniaturas_lana.py --todos    (todos)
  ... --ver   solo enseña la lista, no cambia nada
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(AQUI))

import canal as canal_mod  # noqa: E402
from agentes import canales, config, youtube  # noqa: E402


def main() -> None:
    todos, ver = "--todos" in sys.argv, "--ver" in sys.argv
    estado = json.loads((config.BASE / "oficina_estado.json").read_text(encoding="utf-8"))
    fraudes = {c["id"] for c in canales.lista() if c.get("nicho") == "fraudes" or c["id"] == "fraudes" or "lana" in str(c.get("nombre", "")).lower()}
    print(f"Canales de Cuida Tu Lana: {', '.join(sorted(fraudes)) or 'NINGUNO (revisa la pestaña de canales)'}")
    suyos = []
    for p in estado.get("proyectos", {}).values():
        carpeta = config.SALIDA / p["id"]
        f = carpeta / "publicado.json"
        pub = json.loads(f.read_text(encoding="utf-8")) if f.exists() else dict(p.get("publicado") or {})
        cid = p.get("canal") or canal_mod._canal_de(p["id"])
        if pub.get("youtube") and cid in fraudes:
            suyos.append((p, pub, cid))
    suyos.sort(key=lambda x: x[0].get("publicado_t") or x[0].get("creado") or 0)
    llave = lambda x: re.sub(r"[^a-z0-9]", "", str(x or "").lower())  # noqa: E731
    if not todos:
        i = next((k for k, (p, _, _) in enumerate(suyos) if "moneyman" in llave(p["id"]) or "moneyman" in llave(p.get("titulo"))), None)
        if i is None:
            print("⚠️ No encontré el video de MoneyMan; hago todos los del canal.")
        else:
            suyos = suyos[i:]
    print(f"Videos a cambiar: {len(suyos)}")
    for p, _, _ in suyos:
        print(f"  · {p.get('titulo')}")
    if ver:
        return
    orden_f = config.BASE / "orden_miniaturas_lana.json"
    orden = json.loads(orden_f.read_text(encoding="utf-8")) if orden_f.exists() else {"hasta": time.time(), "hechos": []}
    bien = 0
    for p, pub, cid in suyos:
        carpeta = config.SALIDA / p["id"]
        leer = lambda n: json.loads((carpeta / n).read_text(encoding="utf-8")) if (carpeta / n).exists() else {}  # noqa: E731
        guion = leer("guion.json")
        if not guion:
            print(f"✖ {p.get('titulo')}: no tiene guion guardado")
            continue
        try:
            opciones = canal_mod.miniaturas_marca(carpeta, leer("ficha.json"), leer("imagenes.json"), guion, cid)
            minis = leer("miniaturas.json") or {}
            elegida = min(int(minis.get("elegida") or 0), len(opciones) - 1)
            if (carpeta / "miniatura.jpg").exists() and not (carpeta / "miniatura-captura.jpg").exists():
                shutil.copyfile(carpeta / "miniatura.jpg", carpeta / "miniatura-captura.jpg")
            shutil.copyfile(carpeta / opciones[elegida]["archivo"], carpeta / "miniatura.jpg")
            (carpeta / "miniaturas.json").write_text(json.dumps({**minis, "opciones": opciones, "elegida": elegida,
                                                                  "razon": "Diseño de Cuida Tu Lana"},
                                                                 ensure_ascii=False, indent=2), encoding="utf-8")
            youtube.poner_miniatura(pub["youtube"], carpeta / "miniatura.jpg", canal=pub.get("canal") or cid)
        except Exception as exc:  # noqa: BLE001
            print(f"✖ {p.get('titulo')}: {str(exc)[:200]}")
            if "rate" in str(exc).lower():
                print("YouTube pidió una pausa: vuelve a correr esto en una hora y sigue con los que faltan.")
                break
            continue
        bien += 1
        if p["id"] not in orden["hechos"]:
            orden["hechos"].append(p["id"])
        orden_f.write_text(json.dumps(orden, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"✔ {p.get('titulo')}  →  {pub['youtube']}")
        time.sleep(3)
    print(f"\nListo: cambié {bien} de {len(suyos)} miniaturas.")


if __name__ == "__main__":
    main()
