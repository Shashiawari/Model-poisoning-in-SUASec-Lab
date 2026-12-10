import argparse
import json
from pathlib import Path
from .ml import load_fixtures, train, metrics, canonical


def main():

    parser = argparse.ArgumentParser(
        description="training and evaluation of the model"
    )
    parser.add_argument(
        "--output", type=Path, default=Path(__file__).with_name("model.json")
    )
    args = parser.parse_args()
    splits = load_fixtures()
    model = train(splits["train"])
    args.output.write_text(canonical(model), encoding="utf-8")
    print("Model iss saved in " + str(args.output.resolve()))
    print(json.dumps(metrics(model, splits["test"]), indent=2))


if __name__ == "__main__":
    main()
