# Componentes de terceiros

Horizonte utiliza Python, SQLite e os módulos QtCore, QtGui, QtWidgets e QtNetwork do PySide6/Qt.
As bibliotecas Qt são distribuídas como DLLs separadas na pasta `_internal`.
Nenhuma biblioteca Qt foi modificada neste projeto.

As licenças incluídas nos pacotes instalados de Python, PySide6 e Shiboken são
copiadas pelo script de build para esta pasta. Preserve-as ao redistribuir.
O ambiente de desenvolvimento está fixado nos arquivos `requirements*.txt`.

Fontes e informações dos componentes:

- Python 3.13: https://www.python.org/downloads/source/
- Qt / PySide6 6.10.2: https://download.qt.io/archive/qtforpython/pyside6/QtForPython-6.10.2-src/
- Código Qt 6.10: https://code.qt.io/cgit/qt/
- Licenças Qt for Python: https://doc.qt.io/qtforpython-6/licenses.html
- SQLite: https://sqlite.org/copyright.html
- PyInstaller: https://pyinstaller.org/en/stable/license.html

Para substituir bibliotecas Qt compatíveis, mantenha o layout de DLLs e plugins
de `_internal/PySide6`. Para regenerar o pacote, use o código-fonte completo e
`tools/build_windows.py`. As dependências não são parte da identidade visual
do Horizonte.


A exportação PDF utiliza ReportLab 4.5.1, Pillow 13.0.0 e charset-normalizer 3.5.2.
O PDF incorpora Bitstream Vera/Vera Bold distribuídas com ReportLab. O script
copia os avisos e licenças desses pacotes, incluindo o aviso da fonte, para
licencas/. Nenhuma dessas bibliotecas ou fontes foi modificada.

- ReportLab e fonte Vera: https://hg.reportlab.com/hg-public/reportlab/
- Pillow: https://github.com/python-pillow/Pillow
- charset-normalizer: https://github.com/jawah/charset_normalizer

pypdf 7.0.0, pytest e PyInstaller são ferramentas de desenvolvimento/verificação;
pypdf e pytest não são necessários para executar o programa distribuído.

Conexão local no Windows: cryptography 46.0.3 (Apache-2.0/BSD), qrcode 8.2
(BSD), CFFI e pycparser. Avisos e licenças são copiados para licencas/ pelo build.

- cryptography: https://github.com/pyca/cryptography
- qrcode: https://github.com/lincolnloop/python-qrcode
- CFFI: https://foss.heptapod.net/pypy/cffi

O Android utiliza as APIs Android e AndroidX Core (Apache-2.0), ZXing Core
e ZXing Android Embedded 4.3.0 (Apache-2.0), para leitura local do QR Code.
Não utiliza Google Login, Firebase, Google Drive, SDK de telemetria ou CDN.
Os ícones vetoriais e a interface local são recursos do próprio projeto.

- AndroidX: https://android.googlesource.com/platform/frameworks/support/
- ZXing: https://github.com/zxing/zxing
- ZXing Android Embedded: https://github.com/journeyapps/zxing-android-embedded
