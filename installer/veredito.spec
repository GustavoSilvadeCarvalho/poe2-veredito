# PyInstaller: gera dist/PoE2Veredito/PoE2Veredito.exe (pasta, abre mais rápido que arquivo único)
block_cipher = None
a = Analysis(['../veredito.pyw'], pathex=['..'],
             datas=[('../veredito/data', 'veredito/data'), ('../assets', 'assets')],
             hiddenimports=[], excludes=['unittest', 'pydoc', 'test'])
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='PoE2Veredito', console=False,
          icon='../assets/icone.ico', version='version_info.txt')
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name='PoE2Veredito')
