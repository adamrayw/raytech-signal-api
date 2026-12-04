import json

from app.database import SessionLocal
from app.providers.idx_edge import IDXEdgeProvider
from app.services.alert_checker import AlertChecker


def main():
    db = SessionLocal()

    try:
        provider = IDXEdgeProvider()

        checker = AlertChecker(
            provider=provider
        )

        result = checker.run(db)

        print(json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
            default=str,
        ))

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    main()
