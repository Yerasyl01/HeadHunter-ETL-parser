from bronze.pipeline import main as bronze_pipeline
from ml.src.pipeline import main as ml_pipeline


def main() -> None:
    bronze_pipeline()
    ml_pipeline()


if __name__ == "__main__":
    main()
