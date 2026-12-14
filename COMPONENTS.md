# Components and licenses

The Linux AppImage includes its own runtime. Model files and fonts are stored under `usr/lumadub` in the package. All speech processing runs locally.

| Stage | Components |
| --- | --- |
| English transcription | [Whisper small.en](https://huggingface.co/Systran/faster-whisper-small.en), faster-whisper, CTranslate2 and Silero voice activity detection |
| Language checks and speech review | [Multilingual Whisper base](https://huggingface.co/Systran/faster-whisper-base) |
| English to Spanish translation | [OPUS-MT](https://huggingface.co/michaelfeil/ct2fast-opus-mt-en-es) from Helsinki-NLP, SentencePiece and CTranslate2 |
| Spanish synthesis | [Supertonic 3](https://huggingface.co/Supertone/supertonic-3) and ONNX Runtime |
| Audio and timing | NumPy, PyAV and FFmpeg 7.0.2 from imageio-ffmpeg |
| Desktop | Python 3.12, PyQt5, Qt 5 and [Lato](https://www.latofonts.com/) |
| Distribution | [AppImage type 2 runtime](https://github.com/AppImage/type2-runtime) and SquashFS |

Voice A mixes the M1 and M3 profiles with 76% M1 for timbre and 68% M1 for prosody. It uses a fixed pitch adjustment and equalization. No speaker model is trained on the input.

## Third-party notices

Each dependency retains its own terms. The Supertonic 3 weights are subject to the BigScience Open RAIL-M license and its use restrictions, included in `usr/lumadub/models/super/LICENSE`. The release also includes the model card. The Lato font license is under `usr/lumadub/fonts/LICENSE`. Python package metadata and associated notices are under `usr/lib/python3.12/site-packages/`.

The optional Spanish Qt translation catalog is distributed with its [license](LICENSE-QtTranslations). The project does not relicense third-party code, fonts or weights.
