import sys

import pandas as pd

from src.eur_predictor import EURPredictor


def _rename_county(frame):
    """A ``County`` header is the same column as ``county``.

    The forecast looks up ``county``. A file from a spreadsheet often titles
    that column with a capital C.
    """
    for column in list(frame.columns):
        if str(column).strip().lower() in {"county", "county name"} and column != "county":
            return frame.rename(columns={column: "county"})
    return frame


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    data_file = "sample_well.csv"
    early_days = 45
    positional = []
    for arg in argv:
        if arg.startswith("--days="):
            early_days = int(arg.split("=", 1)[1])
        else:
            positional.append(arg)
    if positional:
        data_file = positional[0]
    df = pd.read_csv(data_file)
    df = _rename_county(df)
    result = EURPredictor().predict(df, early_days=early_days)
    if not result["ok"]:
        print(result["reason"])
        return 1
    print(f"EUR: {result['eur_volume']:.0f} bbl ({result['eur_thousands']:.1f} MBO)")
    if result["method"] == "modified_duong":
        print(
            f"{result['method']}: q1={result['q1']:.1f} bbl/d, "
            f"a={result['a']:.3f}, m={result['m']:.3f}, "
            f"economic limit {result['economic_limit']:.0f} bbl/d"
        )
    else:
        print(
            f"{result['method']}: qi={result['qi']:.1f} bbl/d, "
            f"di={result['di']:.6f} /day, b={result['b']:.3f}, "
            f"economic limit {result['economic_limit']:.0f} bbl/d"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
