# Cohere Transcribe 2.0 Nano no Reco

| o quê | de quem | licença |
| --- | --- | --- |
| Modelo [Cohere Transcribe 2.0 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) | Cohere Labs | Apache 2.0 |
| Exportação ONNX int8 [istupakov/cohere-transcribe-2.0-nano-onnx](https://huggingface.co/istupakov/cohere-transcribe-2.0-nano-onnx), revisão `973ca64` | Ilya Stupakov | Apache 2.0 |
| Preparo do áudio, decodificação (`nano.py`) e o filtro `mel128.npz`, a partir do [onnx-asr](https://github.com/istupakov/onnx-asr) 0.14.0 | Copyright (c) 2025 Ilya Stupakov | MIT |

O modelo **não** vai no instalador: o app baixa na primeira vez, só se o usuário o escolher, e confere o SHA256.

## MIT License (onnx-asr)

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
