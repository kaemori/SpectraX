python -m http.server 8000 --directory spectra3

Terrain-generation accuracy is best-effort. The preview uses WebGPU when
available and falls back to software FastNoiseLite otherwise. The fallback
loads FastNoiseLite from jsDelivr and may be slower. Generation does not yield
to the browser and can make the page temporarily unresponsive.

This project is based on Casualties: Unknown. All rights reserved to the
original creator(s). Thanks to Jimmyking for supplying the game assets and to
Comradefoxx for the support.
