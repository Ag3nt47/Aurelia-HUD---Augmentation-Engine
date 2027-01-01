"""Makes aurelia/data/where8.onnx: the network that finds lettering, with its fifteen heaviest layers in 8 bits.

    python tools/build_where8.py DETECTOR.onnx VIDEO [VIDEO ...]

DETECTOR is inference.onnx of PaddlePaddle/PP-OCRv5_mobile_det_onnx. The videos show the converter what values come up; any street
videos do. Needs onnx, onnxruntime and opencv. All layers in 8 bits find next to nothing (2 of 451 boxes): the first ones, with few
channels, and the small ones that weigh the others must stay as they are. Of these fifteen it lost 4 of 451 in six videos it had not
seen, none of them a sure one, in half the time.
"""

import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnx.version_converter
from onnxruntime.quantization import CalibrationDataReader, CalibrationMethod, QuantFormat, QuantType, quantize_static
from onnxruntime.quantization.shape_inference import quant_pre_process

LEAST = 20000                   # weights: smaller layers stay as they are


def given(picture, longest):
    height, width = picture.shape[:2]
    scale = longest / max(height, width)
    tall, wide = (max(32, round(v * scale / 32) * 32) for v in (height, width))
    small = cv2.resize(picture, (wide, tall), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC).astype(np.float32) / 255
    return ((small - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)).transpose(2, 0, 1)[None]


class Shown(CalibrationDataReader):
    def __init__(self, videos):
        self.all = []
        for video in videos:
            film = cv2.VideoCapture(video)
            for n in range(5):
                film.set(cv2.CAP_PROP_POS_FRAMES, int(film.get(cv2.CAP_PROP_FRAME_COUNT) * (n + 0.3) / 5))
                there, picture = film.read()
                if there:
                    height, width = picture.shape[:2]
                    top, left = (0.0 if n % 2 else 0.4), (0.0 if n % 3 else 0.48)
                    self.all += [given(picture, 640), given(picture[int(top * height):int((top + 0.45) * height), int(left * width):int((left + 0.52) * width)], 960)]
        self.left = iter(self.all)

    def get_next(self):
        one = next(self.left, None)
        return None if one is None else {"x": one}


def main():
    detector, videos = sys.argv[1], sys.argv[2:]
    out = Path(__file__).resolve().parents[1] / "aurelia" / "data" / "where8.onnx"
    with tempfile.TemporaryDirectory() as folder:
        newer, ready = str(Path(folder) / "newer.onnx"), str(Path(folder) / "ready.onnx")
        onnx.save(onnx.version_converter.convert_version(onnx.load(detector), 13), newer)
        quant_pre_process(newer, ready, skip_symbolic_shape=True)
        graph = onnx.load(ready).graph
        weights = {one.name: int(np.prod(one.dims)) for one in graph.initializer}
        whole = lambda node: next((a.i for a in node.attribute if a.name == "group"), 1) == 1      # noqa: E731
        made = {name: node for node in graph.node for name in node.output}
        weighs = lambda node: node.input[0] in made and made[node.input[0]].op_type == "GlobalAveragePool"      # noqa: E731
        after = lambda node: any(one.op_type == "HardSigmoid" for one in graph.node if set(one.input) & set(node.output))      # noqa: E731
        heavy = [node.name for node in graph.node if node.op_type == "Conv" and whole(node) and weights.get(node.input[1], 0) >= LEAST and not weighs(node) and not after(node)]
        print(len(heavy), "layers in 8 bits")
        quantize_static(ready, str(out), Shown(videos), quant_format=QuantFormat.QDQ, op_types_to_quantize=["Conv"], nodes_to_quantize=heavy, per_channel=True, reduce_range=True,
                        activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8, calibrate_method=CalibrationMethod.MinMax)
    model = onnx.load(str(out))
    model.ir_version = 8                        # so that the library that comes with the graphics card reads it too
    del model.metadata_props[:]
    onnx.checker.check_model(model)
    onnx.save(model, str(out))
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
