import re
import sys

src = open(sys.argv[1], encoding="utf-8").read()
ini = src.index("_CORRECCION = ")
fin = src.index("def _leer(")
ns = {"re": re}
exec(src[ini:fin], ns)
for m in ["Aeroméxico? No: Aero California", "¿Aeroméxico? No: Aero California [investigar]",
          "Mexicana no, Aerolíneas Mexicana", "Toys R Us", "Bed Bath & Beyond", "AHMSA (Altos Hornos)",
          "Blockbuster [investigar]", "  Sears   ", "Nokia", "Blockbuster?", "AEROMÉXICO? NO: AERO CALIFORNIA"]:
    print(repr(m), "->", repr(ns["_marca_limpia"](m)), "| descartada:", repr(ns["_marca_descartada"](m)))
