"""Gera version_info.txt (metadados do .exe) a partir de veredito/version.py."""
import os, re
here = os.path.dirname(os.path.abspath(__file__))
v = re.search(r'VERSION = "([^"]+)"', open(os.path.join(here, "..", "veredito", "version.py")).read()).group(1)
n = tuple(int(x) for x in v.split(".")) + (0,)
open(os.path.join(here, "version_info.txt"), "w").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={n}, prodvers={n}),
  kids=[StringFileInfo([StringTable('041604b0', [
    StringStruct('FileDescription', 'PoE2 Veredito'),
    StringStruct('ProductName', 'PoE2 Veredito'),
    StringStruct('FileVersion', '{v}'),
    StringStruct('ProductVersion', '{v}')])]),
  VarFileInfo([VarStruct('Translation', [1046, 1200])])])
""")
print(v)
