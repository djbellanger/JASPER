# Hey Jasper keyword model

Keyword spotter for "hey jasper", "okay jasper" and "ok jasper", used by the phone app (`WakeService.java`, copied into its assets at build time) and the
Pi listener (`jasper/listener.py`).

- Model: sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01 (int8), from the k2-fsa/sherpa-onnx
  `kws-models` release. Apache License 2.0.
- `keywords.txt`: the wake phrases as the model's word pieces (made with the model's `bpe.model`), a few
  spellings of each so it's easier to catch. `@NAME` is what the spotter reports.
